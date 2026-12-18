from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class QueueIn(BaseModel):
    job_id: uuid.UUID


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    job_id: uuid.UUID
    tailored_resume_id: uuid.UUID | None
    status: str
    status_reason: str | None
    submission_timestamp: datetime | None
    submission_evidence: dict
    platform_reference: str | None
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime
    job_title: str | None = None
    company_name: str | None = None
    job_url: str | None = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    event_type: str
    from_status: str | None
    to_status: str | None
    actor: str
    event_details: dict
    event_timestamp: datetime


class ManualStatus(BaseModel):
    """Manual tracking (PRD 5.10). 'submitted' by you needs a note saying how you know."""
    status: Literal["submitted", "acknowledged", "failed"]
    note: str = Field(min_length=1, max_length=1000)


class ApplicationsPage(BaseModel):
    items: list[ApplicationOut]
    counts: dict[str, int]
    submitted_today: int
    daily_limit: int


class AgentRegisterIn(BaseModel):
    agent_name: str = Field(min_length=1, max_length=100)


class AgentRegistered(BaseModel):
    agent_id: uuid.UUID
    token: str  # shown once


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    agent_name: str
    agent_version: str | None
    status: str
    last_seen_at: datetime | None
    created_at: datetime


class HeartbeatIn(BaseModel):
    agent_version: str = Field(max_length=32)


class TaskSummary(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    task_type: str
    status: str
    idempotency_key: str
    expires_at: datetime


class ProgressIn(BaseModel):
    stage: Literal["opened", "filling", "uploaded", "review", "submitting"]
    note: str | None = Field(default=None, max_length=500)


class AwaitUserIn(BaseModel):
    kind: Literal["captcha", "otp", "login_required", "missing_info", "ambiguous_question",
                  "unexpected_page", "review_before_submit", "security_challenge"]
    reason: str = Field(max_length=500)
    fields: list[str] = []


class CompleteIn(BaseModel):
    """Submission evidence: the confirmation page the agent saw. A click alone is not evidence."""
    idempotency_key: str
    confirmation_url: str = Field(max_length=1000)
    confirmation_text: str = Field(min_length=3, max_length=1000)
    platform_reference: str | None = Field(default=None, max_length=200)
    submitted_by: Literal["agent", "user_in_agent_browser"] = "agent"


class FailIn(BaseModel):
    error: str = Field(max_length=1000)
    retryable: bool = False


OUTCOME_KINDS = ("recruiter_contact", "assessment", "interview_invited", "interview_completed", "rejected", "offer",
                 "offer_accepted", "offer_declined", "withdrawn")
OutcomeKind = Literal["recruiter_contact", "assessment", "interview_invited", "interview_completed", "rejected",
                      "offer", "offer_accepted", "offer_declined", "withdrawn"]


class OutcomeIn(BaseModel):
    kind: OutcomeKind
    occurred_at: datetime | None = None  # defaults to now
    note: str | None = Field(None, max_length=1000)


class OutcomeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    application_id: uuid.UUID
    kind: str
    occurred_at: datetime
    note: str | None
    source: str
