import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select, true

from app.api.deps import DB, CurrentUser
from app.db.base import utcnow
from app.models import DiscoveryRun, Job, JobMatch, UserJob
from app.schemas.jobs import JobDetail, JobOut, JobPage, MatchOut, MatchReview, RunOut
from app.services.discovery.runner import run_discovery
from app.services.matching.service import ProfileNotApproved, analyze, analyze_pending, latest_match, load_context

router = APIRouter(tags=["jobs"])


def _row(job: Job, uj: UserJob, detail=False, score: int | None = None):
    data = {c: getattr(job, c) for c in JobOut.model_fields if hasattr(job, c)}
    data |= {"status": uj.status, "filter_reasons": uj.filter_reasons or [],
             "duplicate_of_job_id": uj.duplicate_of_job_id, "discovered_at": uj.discovered_at, "match_score": score}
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
        base = base.where(UserJob.status.in_([x.strip() for x in status_.split(",") if x.strip()]))
    if q:
        like = f"%{q.lower()}%"
        base = base.where(or_(func.lower(Job.job_title).like(like), func.lower(Job.company_name).like(like),
                              func.lower(Job.location).like(like)))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    latest = (select(JobMatch.job_id, JobMatch.match_score,
                     func.row_number().over(partition_by=JobMatch.job_id, order_by=JobMatch.created_at.desc()).label("rn"))
              .where(JobMatch.user_id == user.id).subquery())
    scored = base.add_columns(latest.c.match_score).outerjoin(
        latest, (latest.c.job_id == Job.id) & (latest.c.rn == 1))
    rows = db.execute(scored.order_by(latest.c.match_score.desc().nulls_last(), UserJob.discovered_at.desc(),
                                      Job.job_title).limit(limit).offset(offset)).all()
    return JobPage(items=[_row(j, uj, score=sc) for j, uj, sc in rows], total=total, counts=counts)


@router.post("/jobs/analyze-pending")
def analyze_all(db: DB, user: CurrentUser) -> dict:
    """Match every job still in Discovered (e.g. after approving the profile)."""
    try:
        return analyze_pending(db, user)
    except ProfileNotApproved as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def _user_job(db, user, job_id) -> tuple[Job, UserJob]:
    row = db.execute(select(Job, UserJob).join(UserJob, UserJob.job_id == Job.id)
                     .where(Job.id == job_id, UserJob.user_id == user.id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return row


@router.post("/jobs/{job_id}/analyze", response_model=MatchOut)
def analyze_one(job_id: uuid.UUID, db: DB, user: CurrentUser):
    """(Re-)analyze one job against the current approved profile. Works on filtered jobs too, on request."""
    job, uj = _user_job(db, user, job_id)
    if uj.status == "duplicate":
        raise HTTPException(status.HTTP_409_CONFLICT, "This is a duplicate listing; analyze the original instead")
    try:
        ctx = load_context(db, user)
    except ProfileNotApproved as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    m = analyze(db, user, job, uj, ctx)
    db.commit()
    return m


@router.get("/jobs/{job_id}/match", response_model=MatchOut)
def get_match(job_id: uuid.UUID, db: DB, user: CurrentUser):
    _user_job(db, user, job_id)
    m = latest_match(db, user.id, job_id)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not analyzed yet")
    return m


@router.post("/jobs/{job_id}/review", response_model=MatchOut)
def review_match(job_id: uuid.UUID, body: MatchReview, db: DB, user: CurrentUser):
    """User confirms or overrides the result (e.g. resolves Needs review) and/or rates the match.

    Overriding to eligible is refused when a hard requirement failed: a high score or a click
    must not override a failed hard requirement (PRD 5.5).
    """
    _, uj = _user_job(db, user, job_id)
    m = latest_match(db, user.id, job_id)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not analyzed yet")
    if body.decision:
        if body.decision == "eligible" and any(g["result"] == "fail" for g in m.gates):
            raise HTTPException(status.HTTP_409_CONFLICT, "A hard requirement failed; update your profile and re-analyze")
        m.user_decision = body.decision
        uj.status, uj.status_changed_at = body.decision, utcnow()
    if body.feedback:
        m.user_feedback = body.feedback
    db.commit()
    return m


@router.get("/jobs/{job_id}", response_model=JobDetail)
def get_job(job_id: uuid.UUID, db: DB, user: CurrentUser):
    job, uj = _user_job(db, user, job_id)
    m = latest_match(db, user.id, job_id)
    return _row(job, uj, detail=True, score=m.match_score if m else None)


@router.get("/discovery/runs", response_model=list[RunOut])
def list_runs(db: DB, user: CurrentUser, limit: int = Query(20, le=100)):
    return db.scalars(select(DiscoveryRun).where(DiscoveryRun.user_id == user.id)
                      .order_by(DiscoveryRun.started_at.desc()).limit(limit)).all()
