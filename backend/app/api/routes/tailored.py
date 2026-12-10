import uuid

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.db.base import utcnow
from app.models import Job, TailoredResume, UserJob
from app.schemas.jobs import InaccuracyReport, TailoredOut, TailoredSummary
from app.services.matching.service import ProfileNotApproved
from app.services.resume import storage
from app.services.tailoring.service import NotTailorable, generate

router = APIRouter(tags=["tailored resumes"])
MEDIA = {"pdf": "application/pdf",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _own(db, user, tid) -> TailoredResume:
    t = db.get(TailoredResume, tid)
    if t is None or t.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tailored resume not found")
    return t


@router.post("/jobs/{job_id}/tailor-resume", response_model=TailoredOut, status_code=status.HTTP_201_CREATED)
def tailor_resume(job_id: uuid.UUID, db: DB, user: CurrentUser):
    """Generate a new version for this job. Earlier versions are kept; the master resume is never changed."""
    row = db.execute(select(Job, UserJob).join(UserJob, UserJob.job_id == Job.id)
                     .where(Job.id == job_id, UserJob.user_id == user.id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    try:
        t = generate(db, user, *row)
    except (NotTailorable, ProfileNotApproved) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return t


@router.get("/tailored-resumes", response_model=list[TailoredSummary])
def list_tailored(db: DB, user: CurrentUser, job_id: uuid.UUID | None = None, limit: int = Query(50, le=200)):
    q = (select(TailoredResume, Job).join(Job, Job.id == TailoredResume.job_id)
         .where(TailoredResume.user_id == user.id).order_by(TailoredResume.created_at.desc()).limit(limit))
    if job_id:
        q = q.where(TailoredResume.job_id == job_id)
    return [TailoredSummary(id=t.id, job_id=j.id, job_title=j.job_title, company_name=j.company_name,
                            profile_version=t.profile_version, generation_version=t.generation_version,
                            n_changes=len(t.changes or []), n_reports=len(t.reports or []), created_at=t.created_at)
            for t, j in db.execute(q).all()]


@router.get("/tailored-resumes/{tid}", response_model=TailoredOut)
def get_tailored(tid: uuid.UUID, db: DB, user: CurrentUser):
    return _own(db, user, tid)


@router.get("/tailored-resumes/{tid}/download")
def download_tailored(tid: uuid.UUID, db: DB, user: CurrentUser, format: str = Query("pdf", pattern="^(pdf|docx)$")):
    t = _own(db, user, tid)
    rel = t.pdf_location if format == "pdf" else t.docx_location
    path = storage.path_for(rel)
    return FileResponse(path, media_type=MEDIA[format], filename=path.name)


@router.post("/tailored-resumes/{tid}/report", response_model=TailoredOut)
def report_inaccuracy(tid: uuid.UUID, body: InaccuracyReport, db: DB, user: CurrentUser):
    """User flags inaccurate content (PRD 5.6). Stored for review and for measuring factual errors (PRD 16)."""
    t = _own(db, user, tid)
    t.reports = [*(t.reports or []), {**body.model_dump(), "reported_at": utcnow().isoformat()}]
    db.commit()
    return t
