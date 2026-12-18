from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, utcnow


class Application(Base):
    """One application per user per role (PRD 5.7, 6). States are kept distinct:
    queued → in_progress → (awaiting_user_action ↔ in_progress) → submitted → acknowledged, or failed / expired.
    'submitted' requires evidence from the confirmation page, not just a click.
    """

    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "job_id"), Index("ix_applications_user_status", "user_id", "status"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    tailored_resume_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tailored_resumes.id", ondelete="SET NULL"))
    dedupe_key: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    status_reason: Mapped[str | None] = mapped_column(String(500))
    submission_timestamp: Mapped[datetime | None] = mapped_column()
    submission_evidence: Mapped[dict] = mapped_column(JSONType, default=dict)
    platform_reference: Mapped[str | None] = mapped_column(String(200))
    failure_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ApplicationEvent(Base):
    """Audit trail: every state change with timestamp and reason (PRD 6)."""

    __tablename__ = "application_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(32))  # status_change | note | agent_log
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str | None] = mapped_column(String(24))
    actor: Mapped[str] = mapped_column(String(64))  # user | system | agent:<id>
    event_details: Mapped[dict] = mapped_column(JSONType, default=dict)
    event_timestamp: Mapped[datetime] = mapped_column(default=utcnow)


class DesktopAgent(Base):
    """A paired desktop agent. Authenticates with a random token; only its SHA-256 is stored."""

    __tablename__ = "desktop_agents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    agent_name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    agent_version: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="offline")  # online | offline | revoked
    last_seen_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AutomationTask(Base):
    """Work for the desktop agent. A claim takes a lease; an expired lease makes the task claimable again,
    but the idempotency key + application status stop a second submission (PRD 12)."""

    __tablename__ = "automation_tasks"
    __table_args__ = (Index("ix_tasks_user_status", "user_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    task_type: Mapped[str] = mapped_column(String(16), default="apply")
    # pending | claimed | awaiting_user | completed | failed | expired | cancelled
    status: Mapped[str] = mapped_column(String(16), default="pending")
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("desktop_agents.id", ondelete="SET NULL"))
    lease_expires_at: Mapped[datetime | None] = mapped_column()
    expires_at: Mapped[datetime] = mapped_column()
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ApplicationOutcome(Base):
    """What happened after submitting: recruiter contact, interviews, rejections, offers (PRD 5.10).
    Recorded by the user (source='manual'); email tracking would add source='email' with a confidence."""

    __tablename__ = "application_outcomes"
    __table_args__ = (Index("ix_outcomes_user_kind", "user_id", "kind"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    occurred_at: Mapped[datetime] = mapped_column(default=utcnow)
    note: Mapped[str | None] = mapped_column(String(1000))
    source: Mapped[str] = mapped_column(String(16), default="manual")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
