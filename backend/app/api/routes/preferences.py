from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.models import JobPreferences
from app.schemas.jobs import PreferencesIn, PreferencesOut

router = APIRouter(prefix="/preferences", tags=["preferences"])


def _out(p: JobPreferences, tz: str) -> PreferencesOut:
    return PreferencesOut.model_validate({**{c: getattr(p, c) for c in PreferencesOut.model_fields if c != "timezone"},
                                          "timezone": tz})


@router.get("", response_model=PreferencesOut)
def get_preferences(db: DB, user: CurrentUser):
    p = db.scalar(select(JobPreferences).where(JobPreferences.user_id == user.id))
    if p is None:  # defaults, not yet saved
        p = JobPreferences(user_id=user.id, **PreferencesIn().model_dump(exclude={"timezone"}))
        db.add(p)
        db.commit()
    return _out(p, user.timezone)


@router.put("", response_model=PreferencesOut)
@router.post("", response_model=PreferencesOut, include_in_schema=False)
def save_preferences(body: PreferencesIn, db: DB, user: CurrentUser):
    p = db.scalar(select(JobPreferences).where(JobPreferences.user_id == user.id))
    if p is None:
        p = JobPreferences(user_id=user.id)
        db.add(p)
    for k, v in body.model_dump(exclude={"timezone"}, mode="json").items():
        setattr(p, k, v)
    if body.timezone:
        user.timezone = body.timezone
    db.commit()
    return _out(p, user.timezone)
