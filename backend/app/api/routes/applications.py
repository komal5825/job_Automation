import hashlib
import secrets
import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import DB, CurrentUser
from app.db.base import utcnow
from app.models import Application, ApplicationEvent, DesktopAgent, Job
from app.schemas.applications import (AgentOut, AgentRegistered, AgentRegisterIn, ApplicationOut, ApplicationsPage,
                                      EventOut, ManualStatus, QueueIn)
from app.services.applications import service as svc

router = APIRouter(tags=["applications"])


def _own(db, user, app_id) -> Application:
    a = db.get(Application, app_id)
    if a is None or a.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Application not found")
    return a


def _out(a: Application, job: Job | None) -> ApplicationOut:
    o = ApplicationOut.model_validate(a)
    if job:
        o = o.model_copy(update={"job_title": job.job_title, "company_name": job.company_name, "job_url": job.job_url})
    return o


@router.post("/applications/queue", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def queue_application(body: QueueIn, db: DB, user: CurrentUser):
    try:
        a = svc.queue(db, user, body.job_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except svc.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _out(a, db.get(Job, a.job_id))


@router.get("/applications", response_model=ApplicationsPage)
def list_applications(db: DB, user: CurrentUser, status_: str | None = Query(None, alias="status"),
                      limit: int = Query(100, le=500)):
    svc.housekeeping(db, user.id)
    q = (select(Application, Job).join(Job, Job.id == Application.job_id).where(Application.user_id == user.id)
         .order_by(Application.updated_at.desc()).limit(limit))
    if status_:
        q = q.where(Application.status.in_(status_.split(",")))
    counts = dict(db.execute(select(Application.status, func.count()).where(Application.user_id == user.id)
                             .group_by(Application.status)).all())
    p = svc.prefs_for(db, user.id)
    return ApplicationsPage(items=[_out(a, j) for a, j in db.execute(q).all()], counts=counts,
                            submitted_today=svc.submitted_today(db, user), daily_limit=p.daily_limit if p else 30)


@router.get("/applications/{app_id}", response_model=ApplicationOut)
def get_application(app_id: uuid.UUID, db: DB, user: CurrentUser):
    a = _own(db, user, app_id)
    return _out(a, db.get(Job, a.job_id))


@router.get("/applications/{app_id}/events", response_model=list[EventOut])
def application_events(app_id: uuid.UUID, db: DB, user: CurrentUser):
    _own(db, user, app_id)
    return db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == app_id)
                      .order_by(ApplicationEvent.event_timestamp)).all()


@router.put("/applications/{app_id}/status", response_model=ApplicationOut)
def set_status(app_id: uuid.UUID, body: ManualStatus, db: DB, user: CurrentUser):
    """Manual update, e.g. you finished it yourself in the browser, or the company acknowledged it."""
    a = _own(db, user, app_id)
    try:
        if body.status == "submitted" and a.status == "queued":
            svc.transition(db, a, "in_progress", "user", "Applied manually")
        svc.transition(db, a, body.status, "user", body.note)
    except svc.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if body.status == "submitted":
        a.submission_timestamp = utcnow()
        a.submission_evidence = {"source": "user", "note": body.note}
    if body.status == "failed":
        a.failure_reason = body.note
    from app.models import AutomationTask
    for t in db.scalars(select(AutomationTask).where(AutomationTask.application_id == a.id,
                                                     AutomationTask.status.in_(("pending", "claimed", "awaiting_user")))):
        t.status = "completed" if body.status in svc.DONE else "cancelled"
    db.commit()
    return _out(a, db.get(Job, a.job_id))


@router.post("/applications/{app_id}/cancel", response_model=ApplicationOut)
def cancel_application(app_id: uuid.UUID, db: DB, user: CurrentUser):
    a = _own(db, user, app_id)
    try:
        svc.cancel(db, a)
    except svc.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _out(a, db.get(Job, a.job_id))


@router.post("/applications/{app_id}/retry", response_model=ApplicationOut)
def retry_application(app_id: uuid.UUID, db: DB, user: CurrentUser):
    a = _own(db, user, app_id)
    try:
        svc.retry(db, user, a)
    except svc.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _out(a, db.get(Job, a.job_id))


# ---- agent management (user side)

@router.post("/agent/register", response_model=AgentRegistered, status_code=status.HTTP_201_CREATED)
def register_agent(body: AgentRegisterIn, db: DB, user: CurrentUser):
    """Pair a desktop agent. The token is shown once; only its hash is stored."""
    token = "ats_agent_" + secrets.token_urlsafe(32)
    a = DesktopAgent(user_id=user.id, agent_name=body.agent_name, token_hash=hashlib.sha256(token.encode()).hexdigest())
    db.add(a)
    db.commit()
    return AgentRegistered(agent_id=a.id, token=token)


@router.get("/agents", response_model=list[AgentOut])
def list_agents(db: DB, user: CurrentUser):
    return db.scalars(select(DesktopAgent).where(DesktopAgent.user_id == user.id, DesktopAgent.status != "revoked")
                      .order_by(DesktopAgent.created_at)).all()


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_agent(agent_id: uuid.UUID, db: DB, user: CurrentUser):
    a = db.get(DesktopAgent, agent_id)
    if a is None or a.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    a.status = "revoked"
    db.commit()
