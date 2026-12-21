"""Application lifecycle, task queue and daily limit (PRD 5.7, 5.8, 6, 12)."""
from datetime import datetime, timedelta, timezone
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.services.discovery.links import is_job_portal
from app.models import (Application, ApplicationEvent, AutomationTask, DesktopAgent, Job, JobPreferences,
                        TailoredResume, User, UserJob)

TASK_TTL = timedelta(hours=72)
LEASE = timedelta(minutes=10)

TRANSITIONS = {
    "queued": {"in_progress", "expired", "failed"},
    "in_progress": {"awaiting_user_action", "submitted", "failed", "queued", "expired"},
    "awaiting_user_action": {"in_progress", "submitted", "failed", "expired"},
    "submitted": {"acknowledged"},
    "acknowledged": set(),
    "failed": {"queued"},
    "expired": {"queued"},
}
OPEN = ("queued", "in_progress", "awaiting_user_action")
DONE = ("submitted", "acknowledged")
# Stages after which a lost agent might already have submitted: never retry automatically.
RISKY_STAGES = {"submitting"}


class Conflict(Exception):
    pass


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


def transition(db: Session, app: Application, to: str, actor: str, reason: str | None = None, **details):
    if to == app.status:
        return
    if to not in TRANSITIONS[app.status]:
        raise Conflict(f"Can't move an application from {app.status} to {to}")
    db.add(ApplicationEvent(application_id=app.id, event_type="status_change", from_status=app.status,
                            to_status=to, actor=actor, event_details={"reason": reason, **details}))
    app.status, app.status_reason, app.updated_at = to, reason, utcnow()


def prefs_for(db: Session, user_id) -> JobPreferences | None:
    return db.scalar(select(JobPreferences).where(JobPreferences.user_id == user_id))


def submitted_today(db: Session, user: User) -> int:
    tz = ZoneInfo(user.timezone)
    start_local = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    start = start_local.astimezone(timezone.utc)
    return db.scalar(select(func.count(Application.id)).where(
        Application.user_id == user.id, Application.submission_timestamp >= start,
        Application.status.in_(DONE))) or 0


def _new_task(db: Session, app: Application) -> AutomationTask:
    t = AutomationTask(user_id=app.user_id, application_id=app.id, idempotency_key=uuid.uuid4().hex,
                       expires_at=utcnow() + TASK_TTL)
    db.add(t)
    return t


def queue(db: Session, user: User, job_id, actor: str = "user") -> Application:
    row = db.execute(select(Job, UserJob).join(UserJob, UserJob.job_id == Job.id)
                     .where(Job.id == job_id, UserJob.user_id == user.id)).first()
    if row is None:
        raise LookupError("Job not found")
    job, uj = row
    if not job.is_active:
        raise Conflict("This job is closed")
    if is_job_portal(job.apply_url or job.job_url):
        raise Conflict("Apply to this one yourself: LinkedIn, Naukri and Indeed don't allow automated applications")
    tr = db.scalar(select(TailoredResume).where(TailoredResume.user_id == user.id, TailoredResume.job_id == job.id)
                   .order_by(TailoredResume.created_at.desc()).limit(1))
    if tr is None or uj.status not in ("resume_generated", "eligible", "needs_review"):
        raise Conflict("Generate a tailored resume for an eligible job first")
    existing = db.scalar(select(Application).where(Application.user_id == user.id, Application.job_id == job.id))
    if existing:
        raise Conflict(f"Already {existing.status.replace('_', ' ')} for this job")
    same_role = db.scalar(select(Application).where(Application.user_id == user.id,
                                                    Application.dedupe_key == job.dedupe_key,
                                                    Application.status.notin_(("failed", "expired"))))
    if same_role:
        raise Conflict("You already applied to this role via another listing")
    app = Application(user_id=user.id, job_id=job.id, tailored_resume_id=tr.id, dedupe_key=job.dedupe_key,
                      status="queued")
    db.add(app)
    db.flush()
    db.add(ApplicationEvent(application_id=app.id, event_type="status_change", to_status="queued", actor=actor,
                            event_details={"reason": "Queued for the desktop agent"}))
    _new_task(db, app)
    db.flush()
    return app


def auto_queue(db: Session, user: User, job_ids: list) -> int:
    p = prefs_for(db, user.id)
    if not (p and p.automation_enabled and p.auto_queue):
        return 0
    n = 0
    for jid in job_ids:
        try:
            queue(db, user, jid, actor="system")
            n += 1
        except (Conflict, LookupError):
            continue
    db.commit()
    return n


def retry(db: Session, user: User, app: Application) -> Application:
    if app.status not in ("failed", "expired"):
        raise Conflict("Only failed or expired applications can be retried")
    job = db.get(Job, app.job_id)
    if not job.is_active:
        raise Conflict("This job is closed")
    transition(db, app, "queued", "user", "Retried by you")
    app.failure_reason = None
    _new_task(db, app)
    return app


def cancel(db: Session, app: Application, actor="user"):
    if app.status not in OPEN:
        raise Conflict("Only queued or in-progress applications can be cancelled")
    for t in db.scalars(select(AutomationTask).where(AutomationTask.application_id == app.id,
                                                     AutomationTask.status.in_(("pending", "claimed", "awaiting_user")))):
        t.status = "cancelled"
    transition(db, app, "failed", actor, "Cancelled by you")
    app.failure_reason = "Cancelled"


def housekeeping(db: Session, user_id) -> None:
    """Expire stale tasks; recover tasks whose agent vanished (PRD 8.3, 12)."""
    now = utcnow()
    tasks = db.scalars(select(AutomationTask).where(AutomationTask.user_id == user_id,
                                                    AutomationTask.status.in_(("pending", "claimed", "awaiting_user")))).all()
    for t in tasks:
        app = db.get(Application, t.application_id)
        job = db.get(Job, app.job_id)
        if _aware(t.expires_at) < now or not job.is_active:
            t.status = "expired"
            if app.status in OPEN:
                transition(db, app, "expired", "system", "Job closed" if not job.is_active else "Waited too long in the queue")
        elif t.status == "claimed" and _aware(t.lease_expires_at) and _aware(t.lease_expires_at) < now:
            if (t.last_error or "").startswith("stage:") and t.last_error[6:] in RISKY_STAGES:
                t.status = "awaiting_user"
                transition(db, app, "awaiting_user_action", "system",
                           "The agent lost contact while submitting. Check whether it went through, then mark it.")
            else:
                t.status, t.assigned_agent_id, t.lease_expires_at = "pending", None, None
                transition(db, app, "queued", "system", "Agent lost contact before submitting; re-queued")
    db.commit()


def agent_by_token(db: Session, token_hash: str) -> DesktopAgent | None:
    return db.scalar(select(DesktopAgent).where(DesktopAgent.token_hash == token_hash,
                                                DesktopAgent.status != "revoked"))


def claim(db: Session, agent: DesktopAgent, task_id, user: User) -> AutomationTask:
    p = prefs_for(db, user.id)
    if not (p and p.automation_enabled):
        raise Conflict("Automation is paused")
    if submitted_today(db, user) >= p.daily_limit:
        raise Conflict(f"Daily limit of {p.daily_limit} submissions reached")
    t = db.get(AutomationTask, task_id)
    if t is None or t.user_id != user.id:
        raise LookupError("Task not found")
    if t.status == "claimed" and t.assigned_agent_id == agent.id:
        t.lease_expires_at = utcnow() + LEASE  # idempotent re-claim after a dropped response
        db.commit()
        return t
    res = db.execute(update(AutomationTask).where(AutomationTask.id == task_id, AutomationTask.status == "pending")
                     .values(status="claimed", assigned_agent_id=agent.id, lease_expires_at=utcnow() + LEASE,
                             last_error=None))
    if res.rowcount != 1:
        db.rollback()
        raise Conflict("Task is no longer available")
    db.refresh(t)
    app = db.get(Application, t.application_id)
    transition(db, app, "in_progress", f"agent:{agent.id}", "Agent started the application")
    db.commit()
    return t


def preflight(db: Session, t: AutomationTask, user: User) -> dict:
    """Called by the agent right before it would click Submit (PRD 5.8: recheck immediately before submission)."""
    p = prefs_for(db, user.id)
    app = db.get(Application, t.application_id)
    job = db.get(Job, app.job_id)
    problems = []
    if not (p and p.automation_enabled):
        problems.append("Automation is paused")
    if t.status != "claimed":
        problems.append(f"Task is {t.status}")
    if not job.is_active:
        problems.append("Job is closed")
    if p and submitted_today(db, user) >= p.daily_limit:
        problems.append(f"Daily limit of {p.daily_limit} reached")
    dup = db.scalar(select(Application.id).where(Application.user_id == user.id, Application.id != app.id,
                                                 Application.dedupe_key == app.dedupe_key,
                                                 Application.status.in_(DONE)))
    if dup or app.status in DONE:
        problems.append("Already submitted for this role")
    released = False
    if not problems:
        t.last_error, t.lease_expires_at = "stage:submitting", utcnow() + LEASE
    elif all(x.startswith(("Automation is paused", "Daily limit")) for x in problems) and app.status == "in_progress":
        # Not the job's fault: put it back in the queue untouched, to continue when allowed.
        t.status, t.assigned_agent_id, t.lease_expires_at = "pending", None, None
        transition(db, app, "queued", "system", problems[0] + "; will continue later")
        released = True
    db.commit()
    return {"ok": not problems, "problems": problems, "released": released,
            "submit_mode": p.submit_mode if p else "review"}
