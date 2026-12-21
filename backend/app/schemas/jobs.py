from datetime import datetime
from typing import Literal
import re
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

WorkMode = Literal["remote", "hybrid", "onsite"]


class Range(BaseModel):
    min: float | None = None
    max: float | None = None
    currency: str | None = None


class PreferencesIn(BaseModel):
    preferred_titles: list[str] = []
    locations: list[str] = []
    work_modes: list[WorkMode] = []
    employment_types: list[str] = []
    experience_range: Range = Range()
    salary_range: Range = Range()
    required_skills: list[str] = []
    included_companies: list[str] = []
    excluded_companies: list[str] = []
    max_age_days: int = Field(30, ge=1, le=365)
    match_threshold: int = Field(70, ge=0, le=100)
    automation_enabled: bool = False
    auto_queue: bool = False
    submit_mode: Literal["review", "auto"] = "review"
    daily_limit: int = Field(30, ge=1, le=30)
    discovery_enabled: bool = True
    discovery_times: list[str] = Field(default=["09:00", "13:00", "18:00"], max_length=6)
    timezone: str | None = None  # IANA name, e.g. Asia/Kolkata; stored on the user

    @field_validator("discovery_times")
    @classmethod
    def _times(cls, v: list[str]) -> list[str]:
        for t in v:
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                raise ValueError(f"Invalid time {t!r}; use HH:MM (24h)")
        return sorted(set(v))

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None:
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError(f"Unknown time zone {v!r}") from exc
        return v


class PreferencesOut(PreferencesIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    timezone: str
    updated_at: datetime


class SourceIn(BaseModel):
    provider: Literal["greenhouse", "lever", "apify"]
    country: str = Field(default="India", pattern=r"^[A-Za-z][A-Za-z ]{1,59}$")  # apify only
    board_token: str = Field(min_length=1, max_length=500)  # board name, or a careers page link
    company_name: str | None = Field(default=None, max_length=200)
    region: Literal["us", "eu"] = "us"

    @field_validator("board_token")
    @classmethod
    def _board_or_link(cls, v: str) -> str:
        v = v.strip()
        if is_link(v) or re.fullmatch(r"[A-Za-z0-9._-]{1,100}", v):
            return v
        raise ValueError("Enter a board name or a careers page link")


def is_link(v: str) -> bool:
    return re.match(r"(https?://|[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+/)\S*$", v, re.I) is not None


class SourcePatch(BaseModel):
    enabled: bool | None = None
    company_name: str | None = Field(default=None, max_length=200)


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    provider: str
    board_token: str
    company_name: str
    region: str
    enabled: bool
    last_fetched_at: datetime | None
    last_error: str | None
    open_jobs: int | None = None


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    trigger: str
    slot: str | None
    status: str
    stats: dict
    errors: list
    started_at: datetime
    finished_at: datetime | None


class JobOut(BaseModel):
    id: uuid.UUID
    source: str
    company_name: str
    job_title: str
    job_url: str
    apply_url: str | None
    location: str | None
    work_mode: str | None
    employment_type: str | None
    department: str | None
    posted_at: datetime | None
    is_active: bool
    status: str
    filter_reasons: list[str]
    duplicate_of_job_id: uuid.UUID | None
    discovered_at: datetime
    match_score: int | None = None


class JobDetail(JobOut):
    job_description: str


class JobPage(BaseModel):
    items: list[JobOut]
    total: int
    counts: dict[str, int]


class MatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    job_id: uuid.UUID
    profile_version: int
    match_score: int
    threshold: int
    score_breakdown: dict
    eligibility_result: str
    gates: list[dict]
    matching_skills: list[str]
    missing_requirements: list[str]
    explanation: list[str]
    jd_summary: dict
    model_version: str
    user_decision: str | None
    user_feedback: str | None
    created_at: datetime
    disclaimer: str = "Internal job-fit estimate. Not an employer's ATS score; it can't guarantee interviews."


class MatchReview(BaseModel):
    decision: Literal["eligible", "skipped"] | None = None
    feedback: Literal["good_match", "bad_match"] | None = None


class TailoredOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    job_id: uuid.UUID
    source_resume_id: uuid.UUID | None
    match_id: uuid.UUID | None
    profile_version: int
    generated_content: dict
    changes: list[dict]
    warnings: list[str]
    generation_version: str
    reports: list[dict]
    created_at: datetime


class TailoredSummary(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    job_title: str
    company_name: str
    profile_version: int
    generation_version: str
    n_changes: int
    n_reports: int
    created_at: datetime


class InaccuracyReport(BaseModel):
    section: str = Field(max_length=100)  # e.g. "skills", "experience[0]", "summary"
    note: str = Field(min_length=1, max_length=1000)
