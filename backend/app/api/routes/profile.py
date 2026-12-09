from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.models import CandidateProfile, CandidateProfileVersion, Resume
from app.schemas.profile import PROFILE_FIELDS, ProfileOut, ProfileUpdate
from app.schemas.resume import SOURCE_FOR_UNEDITED, ProfileReview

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


def _apply(db, user, changes: dict, sources_for: dict[str, str], approve: bool, source_resume_id=None):
    profile = _get(db, user)
    if profile is None:
        profile = CandidateProfile(user_id=user.id, profile_version=0, field_sources={})
        db.add(profile)
    if not changes and profile.profile_version > 0:
        return profile

    sources = dict(profile.field_sources or {})
    for field, value in changes.items():
        setattr(profile, field, value)
        sources[field] = sources_for[field]
    profile.field_sources = sources
    profile.is_approved = approve
    profile.profile_version += 1
    db.flush()

    snapshot = _snapshot(profile) | {"source_resume_id": str(source_resume_id) if source_resume_id else None}
    db.add(CandidateProfileVersion(
        profile_id=profile.id, user_id=user.id, version=profile.profile_version, snapshot=snapshot,
    ))
    db.commit()
    return profile


@router.put("", response_model=ProfileOut)
def upsert_profile(body: ProfileUpdate, db: DB, user: CurrentUser):
    """Create or update the profile. Any change resets approval: the user must re-approve before automation uses it."""
    changes = body.model_dump(exclude_unset=True, exclude={"source"}, mode="json")
    return _apply(db, user, changes, {f: body.source for f in changes}, approve=False)


@router.put("/review", response_model=ProfileOut)
def save_review(body: ProfileReview, db: DB, user: CurrentUser):
    """Save a reviewed resume extraction (PRD 5.2 steps 5-6).

    Every draft field is written, so empty values clear stale data. Fields the user edited are tagged
    "manual"; untouched fields "resume". Unknown fields in `edited_fields` are rejected.
    """
    resume = db.get(Resume, body.resume_id)
    if resume is None or resume.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume not found")
    changes = body.draft.model_dump(mode="json")
    bad = set(body.edited_fields) - set(changes)
    if bad:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown fields: {sorted(bad)}")
    sources = {f: ("manual" if f in body.edited_fields else SOURCE_FOR_UNEDITED) for f in changes}
    return _apply(db, user, changes, sources, approve=body.approve, source_resume_id=resume.id)


@router.post("/approve", response_model=ProfileOut)
def approve_profile(db: DB, user: CurrentUser):
    """User confirms the reviewed profile (PRD 5.1: review before automation)."""
    profile = _get(db, user)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not created yet")
    profile.is_approved = True
    db.commit()
    return profile
