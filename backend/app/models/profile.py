from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, utcnow


class CandidateProfile(Base):
    """Current approved candidate profile: the source of truth for applications (PRD 5.1, 5.2).

    `field_sources` records where each top-level field came from:
    "resume" (extracted), "manual" (user-entered) or "ai" (generated/reformatted).
    """

    __tablename__ = "candidate_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)

    full_name: Mapped[str | None] = mapped_column(String(200))
    contact_details: Mapped[dict] = mapped_column(JSONType, default=dict)  # email, phone
    location: Mapped[str | None] = mapped_column(String(200))
    preferred_locations: Mapped[list] = mapped_column(JSONType, default=list)
    experience_summary: Mapped[str | None] = mapped_column(String(4000))
    education: Mapped[list] = mapped_column(JSONType, default=list)
    experience: Mapped[list] = mapped_column(JSONType, default=list)
    skills: Mapped[list] = mapped_column(JSONType, default=list)
    projects: Mapped[list] = mapped_column(JSONType, default=list)
    certifications: Mapped[list] = mapped_column(JSONType, default=list)
    links: Mapped[list] = mapped_column(JSONType, default=list)
    work_authorization: Mapped[dict] = mapped_column(JSONType, default=dict)

    field_sources: Mapped[dict] = mapped_column(JSONType, default=dict)
    is_approved: Mapped[bool] = mapped_column(default=False)
    profile_version: Mapped[int] = mapped_column(Integer, default=1)

    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class CandidateProfileVersion(Base):
    """Immutable snapshot per profile version, so tailored resumes can cite the exact facts used (PRD 5.6)."""

    __tablename__ = "candidate_profile_versions"
    __table_args__ = (UniqueConstraint("profile_id", "version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_profiles.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
