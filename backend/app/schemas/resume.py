from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict

from app.schemas.profile import (
    Certification, ContactDetails, Education, Experience, FieldSource, Link, Project,
)

Confidence = Literal["high", "low", "missing"]


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    file_name: str
    file_type: str
    size_bytes: int
    is_master: bool
    created_at: datetime
    has_text: bool = False


class ProfileDraft(BaseModel):
    """Profile fields extracted from a resume. Unknown stays None/empty, never guessed."""

    full_name: str | None = None
    contact_details: ContactDetails = ContactDetails()
    location: str | None = None
    experience_summary: str | None = None
    education: list[Education] = []
    experience: list[Experience] = []
    skills: list[str] = []
    projects: list[Project] = []
    certifications: list[Certification] = []
    links: list[Link] = []


class ExtractionResult(BaseModel):
    resume_id: uuid.UUID
    extractor: str  # e.g. "heuristic-v1", "ollama:llama3.1:8b"
    draft: ProfileDraft
    confidence: dict[str, Confidence]
    warnings: list[str] = []


class ProfileReview(BaseModel):
    """User-approved result of reviewing an extraction (PUT /api/profile/review).

    Fields in `edited_fields` were changed by the user and are tagged "manual";
    the rest are tagged "resume". Saving also approves the profile, since the user just reviewed it.
    """

    resume_id: uuid.UUID
    draft: ProfileDraft
    edited_fields: list[str] = []
    approve: bool = True


SOURCE_FOR_UNEDITED: FieldSource = "resume"
