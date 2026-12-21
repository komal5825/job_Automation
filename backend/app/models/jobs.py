from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, utcnow

DEFAULT_TIMES = ["09:00", "13:00", "18:00"]


class JobPreferences(Base):
    """One active search profile per user (PRD 5.3). Multiple saved profiles are a later iteration."""

    __tablename__ = "job_preferences"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    preferred_titles: Mapped[list] = mapped_column(JSONType, default=list)
    locations: Mapped[list] = mapped_column(JSONType, default=list)
    work_modes: Mapped[list] = mapped_column(JSONType, default=list)  # remote | hybrid | onsite
    employment_types: Mapped[list] = mapped_column(JSONType, default=list)
    experience_range: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"min": 0, "max": 2}
    salary_range: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"min":, "max":, "currency": "INR"}
    required_skills: Mapped[list] = mapped_column(JSONType, default=list)
    included_companies: Mapped[list] = mapped_column(JSONType, default=list)  # preferred, not a filter
    excluded_companies: Mapped[list] = mapped_column(JSONType, default=list)
    max_age_days: Mapped[int] = mapped_column(Integer, default=30)
    match_threshold: Mapped[int] = mapped_column(Integer, default=70)
    # Automation (PRD 5.7, 5.8, 13.3). Off until the user turns it on.
    automation_enabled: Mapped[bool] = mapped_column(default=False)
    auto_queue: Mapped[bool] = mapped_column(default=False)  # queue resume_generated jobs automatically
    submit_mode: Mapped[str] = mapped_column(String(16), default="review")  # review: you click Submit | auto
    daily_limit: Mapped[int] = mapped_column(Integer, default=30)
    discovery_enabled: Mapped[bool] = mapped_column(default=True)
    discovery_times: Mapped[list] = mapped_column(JSONType, default=lambda: list(DEFAULT_TIMES))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class JobSource(Base):
    """A company job board the user follows, e.g. Greenhouse board 'airbnb' or Lever site 'spotify'."""

    __tablename__ = "job_sources"
    __table_args__ = (UniqueConstraint("user_id", "provider", "board_token"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32))  # greenhouse | lever | website | apify
    board_token: Mapped[str] = mapped_column(String(100))
    company_name: Mapped[str] = mapped_column(String(200))
    region: Mapped[str] = mapped_column(String(8), default="us")  # lever: us | eu
    enabled: Mapped[bool] = mapped_column(default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column()
    last_error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Job(Base):
    """A job posting, shared across users. Unique per (source, external_job_id)."""

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "external_job_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(32))
    source_board: Mapped[str] = mapped_column(String(100), index=True)
    external_job_id: Mapped[str] = mapped_column(String(100))
    company_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str] = mapped_column(String(300))
    job_description: Mapped[str] = mapped_column(Text, default="")
    job_url: Mapped[str] = mapped_column(String(1000))  # canonical
    apply_url: Mapped[str | None] = mapped_column(String(1000))
    location: Mapped[str | None] = mapped_column(String(300))
    work_mode: Mapped[str | None] = mapped_column(String(16))
    employment_type: Mapped[str | None] = mapped_column(String(64))
    department: Mapped[str | None] = mapped_column(String(200))
    posted_at: Mapped[datetime | None] = mapped_column()
    source_updated_at: Mapped[datetime | None] = mapped_column()
    dedupe_key: Mapped[str] = mapped_column(String(40), index=True)
    discovered_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    is_active: Mapped[bool] = mapped_column(default=True)
    closed_at: Mapped[datetime | None] = mapped_column()


class UserJob(Base):
    """A job as it relates to one user: discovered, filtered out, or a duplicate of another listing.

    Phase 4+ moves it through analyzed / eligible / skipped (PRD 6).
    """

    __tablename__ = "user_jobs"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id"),
        Index("ix_user_jobs_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    # discovered | filtered | duplicate | eligible | needs_review | skipped
    status: Mapped[str] = mapped_column(String(32))
    filter_reasons: Mapped[list] = mapped_column(JSONType, default=list)
    duplicate_of_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("discovery_runs.id", ondelete="SET NULL"))
    discovered_at: Mapped[datetime] = mapped_column(default=utcnow)
    status_changed_at: Mapped[datetime] = mapped_column(default=utcnow)


class DiscoveryRun(Base):
    """Audit log of each discovery run. `slot` (e.g. '2026-12-09 09:00') makes scheduled runs idempotent."""

    __tablename__ = "discovery_runs"
    __table_args__ = (UniqueConstraint("user_id", "slot"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    trigger: Mapped[str] = mapped_column(String(16))  # manual | schedule
    slot: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | succeeded | partial | failed
    stats: Mapped[dict] = mapped_column(JSONType, default=dict)
    errors: Mapped[list] = mapped_column(JSONType, default=list)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column()


class JobMatch(Base):
    """One analysis of a job against a specific profile version (PRD 5.5 'Match result').

    Re-analysis appends a new row; the latest row is current. The score is an internal job-fit estimate.
    """

    __tablename__ = "job_matches"
    __table_args__ = (Index("ix_job_matches_user_job", "user_id", "job_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    profile_version: Mapped[int] = mapped_column(Integer)
    match_score: Mapped[int] = mapped_column(Integer)
    threshold: Mapped[int] = mapped_column(Integer)
    score_breakdown: Mapped[dict] = mapped_column(JSONType)
    eligibility_result: Mapped[str] = mapped_column(String(16))  # eligible | skipped | needs_review
    gates: Mapped[list] = mapped_column(JSONType, default=list)
    matching_skills: Mapped[list] = mapped_column(JSONType, default=list)
    missing_requirements: Mapped[list] = mapped_column(JSONType, default=list)
    explanation: Mapped[list] = mapped_column(JSONType, default=list)
    jd_summary: Mapped[dict] = mapped_column(JSONType, default=dict)
    model_version: Mapped[str] = mapped_column(String(64))
    user_decision: Mapped[str | None] = mapped_column(String(16))  # eligible | skipped (overrides result)
    user_feedback: Mapped[str | None] = mapped_column(String(16))  # good_match | bad_match
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
