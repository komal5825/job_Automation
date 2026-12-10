"""Run matching for a user's jobs and record results + state transitions."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import CandidateProfile, CandidateProfileVersion, Job, JobMatch, JobPreferences, User, UserJob
from app.services.matching.candidate import build_candidate
from app.services.matching.engine import DEFAULT_THRESHOLD, score_job
from app.services.matching.jd import parse_jd

ANALYZABLE = ("discovered", "eligible", "needs_review", "skipped")


class ProfileNotApproved(Exception):
    pass


def _snapshot(db: Session, profile: CandidateProfile) -> dict:
    v = db.scalar(select(CandidateProfileVersion).where(CandidateProfileVersion.profile_id == profile.id,
                                                        CandidateProfileVersion.version == profile.profile_version))
    return v.snapshot if v else {}


def load_context(db: Session, user: User):
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    if profile is None or not profile.is_approved:
        raise ProfileNotApproved("Approve your profile before jobs can be matched")
    prefs = db.scalar(select(JobPreferences).where(JobPreferences.user_id == user.id))
    threshold = prefs.match_threshold if prefs else DEFAULT_THRESHOLD
    snap = _snapshot(db, profile)
    return profile, build_candidate(snap), threshold


def analyze(db: Session, user: User, job: Job, uj: UserJob, ctx) -> JobMatch:
    profile, candidate, threshold = ctx
    jd = parse_jd(job.job_title, job.job_description, candidate.raw_skill_terms)
    r = score_job(jd, candidate, threshold)
    m = JobMatch(user_id=user.id, job_id=job.id, profile_version=profile.profile_version, match_score=r.score,
                 threshold=threshold, score_breakdown=r.breakdown, eligibility_result=r.eligibility,
                 gates=r.gates_dict(), matching_skills=r.matching_skills, missing_requirements=r.missing_skills,
                 explanation=r.reasons, jd_summary=r.jd_summary, model_version=r.model_version)
    db.add(m)
    keep = uj.status == "resume_generated" and r.eligibility == "eligible"
    if not keep:
        uj.status, uj.status_changed_at = r.eligibility, utcnow()
    return m


def analyze_pending(db: Session, user: User, job_ids: list | None = None, limit: int = 500) -> dict:
    """Analyze 'discovered' jobs (optionally only `job_ids`). Returns counts per result."""
    ctx = load_context(db, user)
    q = (select(Job, UserJob).join(UserJob, UserJob.job_id == Job.id)
         .where(UserJob.user_id == user.id, UserJob.status == "discovered", Job.is_active).limit(limit))
    if job_ids is not None:
        q = q.where(Job.id.in_(job_ids))
    counts = {"eligible": 0, "needs_review": 0, "skipped": 0}
    for job, uj in db.execute(q).all():
        counts[analyze(db, user, job, uj, ctx).eligibility_result] += 1
    db.commit()
    return counts


def latest_match(db: Session, user_id, job_id) -> JobMatch | None:
    return db.scalar(select(JobMatch).where(JobMatch.user_id == user_id, JobMatch.job_id == job_id)
                     .order_by(JobMatch.created_at.desc()).limit(1))
