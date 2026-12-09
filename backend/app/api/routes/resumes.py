import hashlib
import uuid

from fastapi import APIRouter, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select, update

from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.models import Resume
from app.schemas.resume import ExtractionResult, ResumeOut
from app.services.ai.extractor import extract_profile
from app.services.resume import storage
from app.services.resume.text import UnsupportedFile, detect_type, extract_text

router = APIRouter(prefix="/resumes", tags=["resumes"])

MEDIA = {"pdf": "application/pdf",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _out(r: Resume) -> ResumeOut:
    return ResumeOut.model_validate(r).model_copy(update={"has_text": bool(r.parsed_text)})


def _own(db, user, resume_id: uuid.UUID) -> Resume:
    r = db.get(Resume, resume_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume not found")
    return r


@router.post("/upload", response_model=ResumeOut, status_code=status.HTTP_201_CREATED)
async def upload(file: UploadFile, db: DB, user: CurrentUser, is_master: bool = Form(True)):
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"File is larger than {get_settings().max_upload_mb} MB")
    name = (file.filename or "resume").rsplit("/", 1)[-1][:255]
    try:
        ftype = detect_type(data, name)
        text = extract_text(data, ftype)
    except UnsupportedFile as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "No text found. Scanned/image-only resumes aren't supported yet.")

    has_master = db.scalar(select(Resume.id).where(Resume.user_id == user.id, Resume.is_master)) is not None
    make_master = is_master or not has_master
    if make_master:
        db.execute(update(Resume).where(Resume.user_id == user.id).values(is_master=False))

    rid = uuid.uuid4()
    rel = storage.save(user.id, rid, ftype, data)
    r = Resume(id=rid, user_id=user.id, file_name=name, storage_location=rel, file_type=ftype,
               size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), is_master=make_master,
               parsed_text=text)
    db.add(r)
    db.commit()
    return _out(r)


@router.get("", response_model=list[ResumeOut])
def list_resumes(db: DB, user: CurrentUser):
    rows = db.scalars(select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc()))
    return [_out(r) for r in rows]


@router.get("/{resume_id}", response_model=ResumeOut)
def get_resume(resume_id: uuid.UUID, db: DB, user: CurrentUser):
    return _out(_own(db, user, resume_id))


@router.get("/{resume_id}/text")
def get_text(resume_id: uuid.UUID, db: DB, user: CurrentUser) -> dict:
    return {"text": _own(db, user, resume_id).parsed_text or ""}


@router.get("/{resume_id}/download")
def download(resume_id: uuid.UUID, db: DB, user: CurrentUser):
    r = _own(db, user, resume_id)
    return FileResponse(storage.path_for(r.storage_location), media_type=MEDIA[r.file_type], filename=r.file_name)


@router.post("/{resume_id}/parse", response_model=ExtractionResult)
def parse(resume_id: uuid.UUID, db: DB, user: CurrentUser):
    """Extract a profile draft. Nothing is saved: the user reviews it, then calls PUT /api/profile/review."""
    r = _own(db, user, resume_id)
    result = extract_profile(r.parsed_text or "")
    return ExtractionResult(resume_id=r.id, extractor=result.name, draft=result.draft,
                            confidence=result.confidence, warnings=result.warnings)


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(resume_id: uuid.UUID, db: DB, user: CurrentUser):
    r = _own(db, user, resume_id)
    storage.delete(r.storage_location)
    db.delete(r)
    db.commit()
