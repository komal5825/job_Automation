"""Endpoints the desktop agent calls. Auth: `X-Agent-Token` header (from /api/agent/register)."""
import hashlib
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import DB
from app.db.base import utcnow
from app.models import (Application, AutomationTask, CandidateProfileVersion, DesktopAgent, Job, TailoredResume,
                        User)
from app.schemas.applications import AwaitUserIn, CompleteIn, FailIn, HeartbeatIn, ProgressIn, TaskSummary
from app.services.applications import service as svc
from app.services.resume import storage

router = APIRouter(prefix="/agent", tags=["desktop agent"])
MIN_AGENT_VERSION = (0, 1, 0)


def current_agent(db: DB, x_agent_token: Annotated[str | None, Header()] = None) -> DesktopAgent:
    if not x_agent_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing agent token")
    agent = svc.agent_by_token(db, hashlib.sha256(x_agent_token.encode()).hexdigest())
    if agent is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown or revoked agent token")
    agent.last_seen_at = utcnow()
    return agent


Agent = Annotated[DesktopAgent, Depends(current_agent)]


def _task(db, agent: DesktopAgent, task_id) -> tuple[AutomationTask, User]:
    t = db.get(AutomationTask, task_id)
    if t is None or t.user_id != agent.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return t, db.get(User, agent.user_id)


def _mine(t: AutomationTask, agent: DesktopAgent):
    if t.assigned_agent_id != agent.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Task is not claimed by this agent")


def _version(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.split(".")[:3])
    except ValueError:
        return (0, 0, 0)


@router.post("/heartbeat")
def heartbeat(body: HeartbeatIn, db: DB, agent: Agent) -> dict:
    if _version(body.agent_version) < MIN_AGENT_VERSION:
        raise HTTPException(status.HTTP_426_UPGRADE_REQUIRED,
                            f"Agent {body.agent_version} is too old; need {'.'.join(map(str, MIN_AGENT_VERSION))}+")
    agent.agent_version, agent.status = body.agent_version, "online"
    db.commit()
    user = db.get(User, agent.user_id)
    p = svc.prefs_for(db, user.id)
    return {"automation_enabled": bool(p and p.automation_enabled), "submit_mode": p.submit_mode if p else "review",
            "daily_limit": p.daily_limit if p else 30, "submitted_today": svc.submitted_today(db, user)}


@router.get("/tasks", response_model=list[TaskSummary])
def available_tasks(db: DB, agent: Agent):
    svc.housekeeping(db, agent.user_id)
    p = svc.prefs_for(db, agent.user_id)
    if not (p and p.automation_enabled):
        return []
    return db.scalars(select(AutomationTask).where(AutomationTask.user_id == agent.user_id,
                                                   AutomationTask.status == "pending")
                      .order_by(AutomationTask.created_at).limit(10)).all()


@router.post("/tasks/{task_id}/claim")
def claim_task(task_id: uuid.UUID, db: DB, agent: Agent) -> dict:
    """Lease the task and return everything needed to apply: job, verified profile facts, resume link."""
    user = db.get(User, agent.user_id)
    try:
        t = svc.claim(db, agent, task_id, user)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except svc.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    app = db.get(Application, t.application_id)
    job = db.get(Job, app.job_id)
    tr = db.get(TailoredResume, app.tailored_resume_id) if app.tailored_resume_id else None
    snap = {}
    if tr:
        v = db.scalar(select(CandidateProfileVersion).where(CandidateProfileVersion.user_id == user.id,
                                                            CandidateProfileVersion.version == tr.profile_version))
        snap = v.snapshot if v else {}
    name = (snap.get("full_name") or "").split()
    contact = snap.get("contact_details") or {}
    links = {(l.get("label") or "").lower(): l.get("url") for l in snap.get("links") or []}
    current = (snap.get("experience") or [{}])[0]
    end = (current.get("end_date") or "").lower()
    current_company = current.get("company") if current and (not end or end in ("present", "current", "now")) else None
    p = svc.prefs_for(db, user.id)
    return {
        "task_id": str(t.id), "idempotency_key": t.idempotency_key, "application_id": str(app.id),
        "lease_expires_at": t.lease_expires_at.isoformat(), "submit_mode": p.submit_mode if p else "review",
        "job": {"source": job.source, "title": job.job_title, "company": job.company_name,
                "job_url": job.job_url, "apply_url": job.apply_url or job.job_url, "external_id": job.external_job_id},
        # Only verified profile facts. Anything not here must not be answered by the agent.
        "profile": {
            "full_name": snap.get("full_name"), "first_name": name[0] if name else None,
            "last_name": " ".join(name[1:]) or None, "email": contact.get("email"), "phone": contact.get("phone"),
            "location": snap.get("location"), "linkedin": links.get("linkedin"), "github": links.get("github"),
            "website": links.get("website") or links.get("portfolio"),
            "current_company": current_company,
            "work_authorization": snap.get("work_authorization") or {},
        },
        "resume": {"download_path": f"/api/agent/tasks/{t.id}/resume", "file_name": f"{name[0] if name else 'Resume'}_Resume.pdf"},
    }


@router.get("/tasks/{task_id}/resume")
def task_resume(task_id: uuid.UUID, db: DB, agent: Agent):
    t, _ = _task(db, agent, task_id)
    _mine(t, agent)
    app = db.get(Application, t.application_id)
    tr = db.get(TailoredResume, app.tailored_resume_id)
    if tr is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No tailored resume")
    return FileResponse(storage.path_for(tr.pdf_location), media_type="application/pdf")


@router.post("/tasks/{task_id}/progress")
def progress(task_id: uuid.UUID, body: ProgressIn, db: DB, agent: Agent) -> dict:
    t, _ = _task(db, agent, task_id)
    _mine(t, agent)
    if t.status not in ("claimed", "awaiting_user"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Task is {t.status}")
    app = db.get(Application, t.application_id)
    if t.status == "awaiting_user":  # user finished the manual step; agent continues
        t.status = "claimed"
        svc.transition(db, app, "in_progress", f"agent:{agent.id}", "Continuing after your action")
    t.last_error = f"stage:{body.stage}"
    t.lease_expires_at = utcnow() + svc.LEASE
    db.commit()
    return {"ok": True, "lease_expires_at": t.lease_expires_at.isoformat()}


@router.post("/tasks/{task_id}/preflight")
def preflight(task_id: uuid.UUID, db: DB, agent: Agent) -> dict:
    t, user = _task(db, agent, task_id)
    _mine(t, agent)
    return svc.preflight(db, t, user)


@router.post("/tasks/{task_id}/awaiting-user")
def awaiting_user(task_id: uuid.UUID, body: AwaitUserIn, db: DB, agent: Agent) -> dict:
    """Pause for a human: CAPTCHA, OTP, unknown/ambiguous question, unexpected page, or review before submit."""
    t, _ = _task(db, agent, task_id)
    _mine(t, agent)
    app = db.get(Application, t.application_id)
    t.status = "awaiting_user"
    t.lease_expires_at = utcnow() + svc.TASK_TTL  # held open in the agent's browser; housekeeping won't requeue it
    try:
        svc.transition(db, app, "awaiting_user_action", f"agent:{agent.id}", body.reason, kind=body.kind,
                       fields=body.fields)
    except svc.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return {"ok": True}


@router.post("/tasks/{task_id}/complete")
def complete(task_id: uuid.UUID, body: CompleteIn, db: DB, agent: Agent) -> dict:
    t, _ = _task(db, agent, task_id)
    if body.idempotency_key != t.idempotency_key:
        raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency key mismatch")
    app = db.get(Application, t.application_id)
    if t.status == "completed":  # repeated report after a network failure: same answer, no change
        return {"ok": True, "application_status": app.status}
    _mine(t, agent)
    if t.status not in ("claimed", "awaiting_user"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Task is {t.status}")
    t.status, t.lease_expires_at = "completed", None
    if app.status == "awaiting_user_action" or app.status == "in_progress":
        svc.transition(db, app, "submitted", f"agent:{agent.id}", "Confirmation page seen",
                       url=body.confirmation_url, submitted_by=body.submitted_by)
    app.submission_timestamp = utcnow()
    app.submission_evidence = body.model_dump(exclude={"idempotency_key", "platform_reference"})
    app.platform_reference = body.platform_reference
    db.commit()
    return {"ok": True, "application_status": app.status}


@router.post("/tasks/{task_id}/fail")
def fail(task_id: uuid.UUID, body: FailIn, db: DB, agent: Agent) -> dict:
    t, _ = _task(db, agent, task_id)
    _mine(t, agent)
    if t.status not in ("claimed", "awaiting_user"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Task is {t.status}")
    app = db.get(Application, t.application_id)
    risky = (t.last_error or "") == "stage:submitting"
    if body.retryable and not risky and t.retry_count < t.max_retries:
        t.status, t.assigned_agent_id, t.lease_expires_at = "pending", None, None
        t.retry_count += 1
        svc.transition(db, app, "queued", f"agent:{agent.id}", f"Temporary problem, will retry: {body.error[:200]}")
    else:
        t.status, t.last_error = "failed", body.error
        svc.transition(db, app, "failed", f"agent:{agent.id}", body.error[:500])
        app.failure_reason = body.error[:500]
    db.commit()
    return {"ok": True, "application_status": app.status}
