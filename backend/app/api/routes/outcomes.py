import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.db.base import utcnow
from app.models import Application, ApplicationEvent, ApplicationOutcome
from app.schemas.applications import OutcomeIn, OutcomeOut

router = APIRouter(tags=["outcomes"])


def _own(db, user, app_id) -> Application:
    a = db.get(Application, app_id)
    if a is None or a.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Application not found")
    return a


@router.get("/applications/{app_id}/outcomes", response_model=list[OutcomeOut])
def list_outcomes(app_id: uuid.UUID, db: DB, user: CurrentUser):
    _own(db, user, app_id)
    return db.scalars(select(ApplicationOutcome).where(ApplicationOutcome.application_id == app_id)
                      .order_by(ApplicationOutcome.occurred_at, ApplicationOutcome.created_at)).all()


@router.post("/applications/{app_id}/outcomes", response_model=OutcomeOut, status_code=status.HTTP_201_CREATED)
def add_outcome(app_id: uuid.UUID, body: OutcomeIn, db: DB, user: CurrentUser):
    a = _own(db, user, app_id)
    if a.status not in ("submitted", "acknowledged"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Record outcomes only after the application is submitted.")
    when = body.occurred_at or utcnow()
    if when.tzinfo is None:
        when = when.replace(tzinfo=utcnow().tzinfo)
    if when > utcnow():
        raise HTTPException(422, "Date cannot be in the future.")
    o = ApplicationOutcome(user_id=user.id, application_id=a.id, kind=body.kind, occurred_at=when, note=body.note)
    db.add(o)
    db.add(ApplicationEvent(application_id=a.id, event_type="outcome", actor="user",
                            event_details={"kind": body.kind, "note": body.note}))
    db.commit()
    db.refresh(o)
    return o


@router.delete("/applications/{app_id}/outcomes/{outcome_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_outcome(app_id: uuid.UUID, outcome_id: uuid.UUID, db: DB, user: CurrentUser):
    _own(db, user, app_id)
    o = db.get(ApplicationOutcome, outcome_id)
    if o is None or o.application_id != app_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Outcome not found")
    db.add(ApplicationEvent(application_id=app_id, event_type="outcome_removed", actor="user",
                            event_details={"kind": o.kind}))
    db.delete(o)
    db.commit()
