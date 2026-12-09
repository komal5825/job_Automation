from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.models import CandidateProfile, CandidateProfileVersion
from app.schemas.profile import PROFILE_FIELDS, ProfileOut, ProfileUpdate

router = APIRouter(prefix="/profile", tags=["profile"])


def _get(db, user) -> CandidateProfile | None:
    return db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))


def _snapshot(p: CandidateProfile) -> dict:
    return {f: getattr(p, f) for f in PROFILE_FIELDS} | {"field_sources": p.field_sources}


@router.get("", response_model=ProfileOut)
def get_profile(db: DB, user: CurrentUser):
    profile = _get(db, user)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not created yet")
    return profile


@router.put("", response_model=ProfileOut)
def upsert_profile(body: ProfileUpdate, db: DB, user: CurrentUser):
    """Create or update the profile. Any change resets approval: the user must re-approve before automation uses it."""
    profile = _get(db, user)
    if profile is None:
        profile = CandidateProfile(user_id=user.id, profile_version=0, field_sources={})
        db.add(profile)

    changes = body.model_dump(exclude_unset=True, exclude={"source"}, mode="json")
    if not changes and profile.profile_version > 0:
        return profile

    sources = dict(profile.field_sources or {})
    for field, value in changes.items():
        setattr(profile, field, value)
        sources[field] = body.source
    profile.field_sources = sources
    profile.is_approved = False
    profile.profile_version += 1
    db.flush()

    db.add(CandidateProfileVersion(
        profile_id=profile.id, user_id=user.id, version=profile.profile_version, snapshot=_snapshot(profile),
    ))
    db.commit()
    return profile


@router.post("/approve", response_model=ProfileOut)
def approve_profile(db: DB, user: CurrentUser):
    """User confirms the reviewed profile (PRD 5.1: review before automation)."""
    profile = _get(db, user)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not created yet")
    profile.is_approved = True
    db.commit()
    return profile
