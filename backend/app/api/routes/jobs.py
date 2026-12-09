import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select, true

from app.api.deps import DB, CurrentUser
from app.models import DiscoveryRun, Job, UserJob
from app.schemas.jobs import JobDetail, JobOut, JobPage, RunOut
from app.services.discovery.runner import run_discovery

router = APIRouter(tags=["jobs"])


def _row(job: Job, uj: UserJob, detail=False):
    data = {c: getattr(job, c) for c in JobOut.model_fields if hasattr(job, c)}
    data |= {"status": uj.status, "filter_reasons": uj.filter_reasons or [],
             "duplicate_of_job_id": uj.duplicate_of_job_id, "discovered_at": uj.discovered_at}
    if detail:
        return JobDetail(**data, job_description=job.job_description)
    return JobOut(**data)


@router.post("/jobs/discover", response_model=RunOut)
def discover_now(db: DB, user: CurrentUser):
    return run_discovery(db, user, trigger="manual")


@router.get("/jobs", response_model=JobPage)
def list_jobs(db: DB, user: CurrentUser,
              status_: str | None = Query(None, alias="status"),
              q: str | None = None, active_only: bool = True,
              limit: int = Query(50, le=200), offset: int = 0):
    base = select(Job, UserJob).join(UserJob, UserJob.job_id == Job.id).where(UserJob.user_id == user.id)
    if active_only:
        base = base.where(Job.is_active)
    counts = dict(db.execute(
        select(UserJob.status, func.count()).join(Job, Job.id == UserJob.job_id)
        .where(UserJob.user_id == user.id, Job.is_active if active_only else true()).group_by(UserJob.status)
    ).all())
    if status_:
        base = base.where(UserJob.status == status_)
    if q:
        like = f"%{q.lower()}%"
        base = base.where(or_(func.lower(Job.job_title).like(like), func.lower(Job.company_name).like(like),
                              func.lower(Job.location).like(like)))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(base.order_by(UserJob.discovered_at.desc(), Job.job_title).limit(limit).offset(offset)).all()
    return JobPage(items=[_row(j, uj) for j, uj in rows], total=total, counts=counts)


@router.get("/jobs/{job_id}", response_model=JobDetail)
def get_job(job_id: uuid.UUID, db: DB, user: CurrentUser):
    row = db.execute(select(Job, UserJob).join(UserJob, UserJob.job_id == Job.id)
                     .where(Job.id == job_id, UserJob.user_id == user.id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return _row(*row, detail=True)


@router.get("/discovery/runs", response_model=list[RunOut])
def list_runs(db: DB, user: CurrentUser, limit: int = Query(20, le=100)):
    return db.scalars(select(DiscoveryRun).where(DiscoveryRun.user_id == user.id)
                      .order_by(DiscoveryRun.started_at.desc()).limit(limit)).all()
