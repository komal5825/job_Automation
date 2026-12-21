"""One discovery run for one user (PRD 5.4 steps 1-6). Matching (step 7+) arrives in Phase 4."""
from datetime import timedelta, timezone
import logging

import httpx
from sqlalchemy import select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import DiscoveryRun, Job, JobPreferences, JobSource, User, UserJob
from app.services.discovery import apify, sources as src
from app.services.discovery.filters import apply_filters
from app.services.discovery.normalize import NormalizedJob

log = logging.getLogger(__name__)

JOB_FIELDS = ("company_name", "job_title", "job_description", "job_url", "apply_url", "location", "work_mode",
              "employment_type", "department", "posted_at", "source_updated_at")


class AlreadyRan(Exception):
    pass


def _searched_today(s: JobSource, now) -> bool:
    at = s.last_fetched_at
    if at is None:
        return False
    return (at.astimezone(timezone.utc) if at.tzinfo else at).date() == now.date()


def _upsert_job(db: Session, nj: NormalizedJob, now) -> tuple[Job, bool]:
    job = db.scalar(select(Job).where(Job.source == nj.source, Job.external_job_id == nj.external_job_id))
    created = job is None
    if created:
        job = Job(source=nj.source, source_board=nj.source_board, external_job_id=nj.external_job_id,
                  discovered_at=now)
        db.add(job)
    for f in JOB_FIELDS:
        setattr(job, f, getattr(nj, f))
    job.dedupe_key = nj.dedupe_key
    job.last_seen_at = now
    job.is_active, job.closed_at = True, None
    db.flush()
    return job, created


def _link_user(db: Session, user: User, job: Job, nj: NormalizedJob, prefs, run: DiscoveryRun, stats: dict, now):
    if db.scalar(select(UserJob.id).where(UserJob.user_id == user.id, UserJob.job_id == job.id)):
        return
    dup = db.scalar(
        select(UserJob.job_id).join(Job, Job.id == UserJob.job_id)
        .where(UserJob.user_id == user.id, Job.dedupe_key == job.dedupe_key, UserJob.job_id != job.id,
               UserJob.status != "duplicate")
        .limit(1)
    )
    if dup:
        uj = UserJob(user_id=user.id, job_id=job.id, status="duplicate", duplicate_of_job_id=dup,
                     filter_reasons=["Same company, title and location as a job already found"])
        stats["duplicates"] += 1
    else:
        reasons = apply_filters(nj, prefs, now)
        uj = UserJob(user_id=user.id, job_id=job.id, status="filtered" if reasons else "discovered",
                     filter_reasons=reasons)
        stats["filtered" if reasons else "new_matches"] += 1
    uj.run_id, uj.discovered_at, uj.status_changed_at = run.id, now, now
    db.add(uj)
    db.flush()


def run_discovery(db: Session, user: User, trigger: str = "manual", slot: str | None = None,
                  client: httpx.Client | None = None) -> DiscoveryRun:
    run = DiscoveryRun(user_id=user.id, trigger=trigger, slot=slot)
    db.add(run)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AlreadyRan(slot) from exc

    prefs = db.scalar(select(JobPreferences).where(JobPreferences.user_id == user.id))
    sources = db.scalars(select(JobSource).where(JobSource.user_id == user.id, JobSource.enabled)).all()
    stats = {"sources": len(sources), "fetched": 0, "new_jobs": 0, "new_matches": 0,
             "filtered": 0, "duplicates": 0, "closed": 0}
    errors: list[dict] = []
    own_client = client is None
    client = client or src.http_client()
    try:
        for s in sources:
            now = utcnow()
            paid = s.provider == "apify"
            if paid and _searched_today(s, now):
                continue  # paid: once a day (UTC)
            try:
                if paid:
                    apify.searches(prefs)  # nothing to search: don't use up today's run
                    s.last_fetched_at = now  # saved first, so a failed or parallel run can't bill twice
                    db.commit()
                    fetched = apify.search(client, s.board_token, prefs)
                else:
                    fetched = src.FETCHERS[s.provider].fetch(client, s.board_token, s.company_name, s.region)
            except src.SourceError as exc:
                s.last_error = str(exc)[:500]
                errors.append({"source": f"{s.provider}:{s.board_token}", "error": str(exc)})
                db.commit()
                continue
            seen = set()
            for nj in fetched:
                if not nj.job_title:
                    continue
                job, created = _upsert_job(db, nj, now)
                seen.add(job.id)
                stats["fetched"] += 1
                stats["new_jobs"] += created
                _link_user(db, user, job, nj, prefs, run, stats, now)
            closed = db.execute(
                update(Job)
                .where(Job.source == s.provider, Job.source_board == s.board_token, Job.is_active,
                       Job.id.not_in(seen) if seen else true(),
                       # A search shows only the top matches: close those unseen for 30 days.
                       Job.last_seen_at < now - timedelta(days=30) if paid else true())
                .values(is_active=False, closed_at=now)
            )
            stats["closed"] += closed.rowcount or 0
            s.last_fetched_at, s.last_error = now, None
            db.commit()
    except Exception as exc:  # unexpected: record, never leave the run "running"
        db.rollback()
        log.exception("Discovery run failed")
        errors.append({"source": "*", "error": type(exc).__name__})
    finally:
        if own_client:
            client.close()

    # PRD 5.4 step 7: send new jobs to matching, if the profile is approved.
    from app.services.matching.service import ProfileNotApproved, analyze_pending
    try:
        new_ids = db.scalars(select(UserJob.job_id).where(UserJob.run_id == run.id, UserJob.status == "discovered")).all()
        if new_ids:
            stats |= analyze_pending(db, user, job_ids=list(new_ids))
            # Journey B step 7: eligible jobs receive tailored resumes.
            from app.services.tailoring.service import tailor_eligible
            stats["resumes_generated"] = tailor_eligible(db, user, job_ids=list(new_ids))
            from app.services.applications.service import auto_queue
            stats["queued"] = auto_queue(db, user, list(new_ids))
    except ProfileNotApproved:
        stats["awaiting_profile_approval"] = 1
    except Exception:
        db.rollback()
        log.exception("Matching after discovery failed")
        errors.append({"source": "matching", "error": "Matching failed; jobs stay in Discovered"})

    run.stats, run.errors, run.finished_at = stats, errors, utcnow()
    source_errors = [e for e in errors if e["source"] != "matching"]
    run.status = ("failed" if source_errors and len(source_errors) >= max(len(sources), 1)
                  else "partial" if errors else "succeeded")
    if not sources:
        run.status = "succeeded"
    db.commit()
    return run
