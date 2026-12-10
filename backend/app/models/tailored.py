from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, utcnow


class TailoredResume(Base):
    """A job-specific resume. Linked to the profile version, master resume, job and match it came from (PRD 5.6)."""

    __tablename__ = "tailored_resumes"
    __table_args__ = (Index("ix_tailored_user_job", "user_id", "job_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("resumes.id", ondelete="SET NULL"))
    match_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job_matches.id", ondelete="SET NULL"))
    profile_version: Mapped[int] = mapped_column(Integer)
    generated_content: Mapped[dict] = mapped_column(JSONType)
    changes: Mapped[list] = mapped_column(JSONType, default=list)
    warnings: Mapped[list] = mapped_column(JSONType, default=list)
    generation_version: Mapped[str] = mapped_column(String(64))
    docx_location: Mapped[str] = mapped_column(String(500))
    pdf_location: Mapped[str] = mapped_column(String(500))
    reports: Mapped[list] = mapped_column(JSONType, default=list)  # user-reported inaccuracies
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
