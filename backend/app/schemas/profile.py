from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field

FieldSource = Literal["resume", "manual", "ai"]

PROFILE_FIELDS = (
    "full_name", "contact_details", "location", "preferred_locations", "experience_summary",
    "education", "experience", "skills", "projects", "certifications", "links", "work_authorization",
)


class Education(BaseModel):
    institution: str
    degree: str | None = None
    field_of_study: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    grade: str | None = None


class Experience(BaseModel):
    company: str
    title: str
    start_date: str | None = None
    end_date: str | None = None
    is_internship: bool = False
    description: str | None = None


class Project(BaseModel):
    name: str
    description: str | None = None
    skills: list[str] = []
    url: str | None = None


class Certification(BaseModel):
    name: str
    issuer: str | None = None
    issued_date: str | None = None


class Link(BaseModel):
    label: str
    url: str


class ContactDetails(BaseModel):
    email: str | None = None
    phone: str | None = None


class WorkAuthorization(BaseModel):
    country: str | None = None
    authorized: bool | None = None  # None = unknown; never guessed
    requires_sponsorship: bool | None = None


class ProfileUpdate(BaseModel):
    """Partial update. Fields you send are stored and tagged with `source` (default: manual)."""

    full_name: str | None = Field(default=None, max_length=200)
    contact_details: ContactDetails | None = None
    location: str | None = None
    preferred_locations: list[str] | None = None
    experience_summary: str | None = Field(default=None, max_length=4000)
    education: list[Education] | None = None
    experience: list[Experience] | None = None
    skills: list[str] | None = None
    projects: list[Project] | None = None
    certifications: list[Certification] | None = None
    links: list[Link] | None = None
    work_authorization: WorkAuthorization | None = None
    source: FieldSource = "manual"


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str | None
    contact_details: dict
    location: str | None
    preferred_locations: list
    experience_summary: str | None
    education: list
    experience: list
    skills: list
    projects: list
    certifications: list
    links: list
    work_authorization: dict
    field_sources: dict[str, FieldSource]
    is_approved: bool
    profile_version: int
    updated_at: datetime
