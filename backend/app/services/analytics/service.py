"""Dashboard numbers (PRD 5.9). Everything is counted from recorded events; unknown outcomes stay unknown."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Application, ApplicationOutcome, Job, JobMatch, TailoredResume, User, UserJob

METRICS = ("discovered", "analyzed", "eligible", "resumes", "submitted", "failed", "skipped")
DONE = ("submitted", "acknowledged")
OPEN = ("queued", "in_progress", "awaiting_user_action")


def _tz(user: User) -> ZoneInfo:
    return ZoneInfo(user.timezone)


def _local_date(dt: datetime | None, tz: ZoneInfo) -> date | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).date()


def _since(days: int, tz: ZoneInfo) -> datetime:
    start = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    return start.astimezone(timezone.utc)


def _events(db: Session, user: User, since: datetime):
    """Yield (metric, utc datetime) for everything that happened since `since`."""
    uid = user.id
    for (t,) in db.execute(select(UserJob.discovered_at).where(UserJob.user_id == uid, UserJob.discovered_at >= since)):
        yield "discovered", t
    for st, t in db.execute(select(UserJob.status, UserJob.status_changed_at)
                            .where(UserJob.user_id == uid, UserJob.status_changed_at >= since,
                                   UserJob.status.in_(("skipped", "filtered")))):
        yield "skipped", t
    for res, t in db.execute(select(JobMatch.eligibility_result, JobMatch.created_at)
                             .where(JobMatch.user_id == uid, JobMatch.created_at >= since)):
        yield "analyzed", t
        if res == "eligible":
            yield "eligible", t
    for (t,) in db.execute(select(TailoredResume.created_at).where(TailoredResume.user_id == uid,
                                                                   TailoredResume.created_at >= since)):
        yield "resumes", t
    for (t,) in db.execute(select(Application.submission_timestamp)
                           .where(Application.user_id == uid, Application.submission_timestamp >= since,
                                  Application.status.in_(DONE))):
        yield "submitted", t
    for (t,) in db.execute(select(Application.updated_at).where(Application.user_id == uid,
                                                                Application.status == "failed",
                                                                Application.updated_at >= since)):
        yield "failed", t


def _bucketed(db: Session, user: User, days: int, key) -> dict:
    tz = _tz(user)
    out: dict = defaultdict(lambda: dict.fromkeys(METRICS, 0))
    for metric, t in _events(db, user, _since(days, tz)):
        d = _local_date(t, tz)
        if d:
            out[key(d)][metric] += 1
    return out


def overview(db: Session, user: User) -> dict:
    tz = _tz(user)
    today = datetime.now(tz).date()
    day = _bucketed(db, user, 1, lambda d: d).get(today, dict.fromkeys(METRICS, 0))
    pending = db.scalar(select(func.count(Application.id)).where(Application.user_id == user.id,
                                                                 Application.status.in_(OPEN))) or 0
    needs_you = db.scalar(select(func.count(Application.id)).where(
        Application.user_id == user.id, Application.status == "awaiting_user_action")) or 0
    totals = dict(db.execute(select(Application.status, func.count()).where(Application.user_id == user.id)
                             .group_by(Application.status)).all())
    return {"date": today.isoformat(), "timezone": user.timezone, "today": {**day, "pending": pending},
            "needs_you": needs_you, "application_totals": totals,
            "total_jobs": db.scalar(select(func.count(UserJob.id)).where(UserJob.user_id == user.id)) or 0}


def daily(db: Session, user: User, days: int = 14) -> list[dict]:
    tz = _tz(user)
    today = datetime.now(tz).date()
    data = _bucketed(db, user, days, lambda d: d)
    return [{"date": (d := today - timedelta(days=i)).isoformat(), **data.get(d, dict.fromkeys(METRICS, 0))}
            for i in range(days - 1, -1, -1)]


def weekly(db: Session, user: User, weeks: int = 8) -> list[dict]:
    tz = _tz(user)
    today = datetime.now(tz).date()
    monday = today - timedelta(days=today.weekday())
    data = _bucketed(db, user, (weeks - 1) * 7 + today.weekday() + 1, lambda d: d - timedelta(days=d.weekday()))
    return [{"week_start": (w := monday - timedelta(weeks=i)).isoformat(), **data.get(w, dict.fromkeys(METRICS, 0))}
            for i in range(weeks - 1, -1, -1)]


def platforms(db: Session, user: User) -> list[dict]:
    rows = db.execute(select(Job.source, Application.status, func.count()).select_from(Application)
                      .join(Job, Job.id == Application.job_id)
                      .where(Application.user_id == user.id).group_by(Job.source, Application.status)).all()
    out: dict = defaultdict(lambda: {"applications": 0, "submitted": 0, "failed": 0})
    for source, status, n in rows:
        out[source]["applications"] += n
        out[source]["submitted"] += n if status in DONE else 0
        out[source]["failed"] += n if status in ("failed", "expired") else 0
    return [{"platform": k, **v} for k, v in sorted(out.items(), key=lambda kv: -kv[1]["applications"])]


def companies(db: Session, user: User, limit: int = 10) -> list[dict]:
    rows = db.execute(select(Job.company_name, func.count()).select_from(Application)
                      .join(Job, Job.id == Application.job_id)
                      .where(Application.user_id == user.id).group_by(Job.company_name)
                      .order_by(func.count().desc()).limit(limit)).all()
    sub = dict(db.execute(select(Job.company_name, func.count()).select_from(Application)
                          .join(Job, Job.id == Application.job_id)
                          .where(Application.user_id == user.id, Application.status.in_(DONE))
                          .group_by(Job.company_name)).all())
    return [{"company": c, "applications": n, "submitted": sub.get(c, 0)} for c, n in rows]


def match_distribution(db: Session, user: User) -> dict:
    latest = (select(JobMatch.job_id, JobMatch.match_score, JobMatch.threshold,
                     func.row_number().over(partition_by=JobMatch.job_id, order_by=JobMatch.created_at.desc()).label("rn"))
              .where(JobMatch.user_id == user.id).subquery())
    rows = db.execute(select(latest.c.match_score, latest.c.threshold).where(latest.c.rn == 1)).all()
    bins = [{"from": b, "to": b + 9 if b < 90 else 100, "count": 0} for b in range(0, 100, 10)]
    for score, _ in rows:
        bins[min(score // 10, 9)]["count"] += 1
    scores = [r[0] for r in rows]
    return {"bins": bins, "analyzed": len(scores), "average": round(sum(scores) / len(scores), 1) if scores else None,
            "threshold": rows[0][1] if rows else None}


def _normalize_reason(r: str | None) -> str:
    r = re.sub(r"\s+", " ", (r or "No reason recorded")).strip()
    r = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27}\b", "", r)
    return r[:80].rstrip(" .:;,")


def failures(db: Session, user: User) -> list[dict]:
    rows = db.execute(select(Application.status, Application.failure_reason, Application.status_reason)
                      .where(Application.user_id == user.id, Application.status.in_(("failed", "expired")))).all()
    c = Counter((status, _normalize_reason(fr or sr)) for status, fr, sr in rows)
    return [{"status": s, "reason": r, "count": n} for (s, r), n in c.most_common(10)]


def responses(db: Session, user: User) -> dict:
    """Outcomes we can actually know. Interviews/rejections/offers come from what you record (manual tracking).
    Until you have recorded at least one outcome they are None, meaning 'not tracked', never 0."""
    n = lambda s: db.scalar(select(func.count(Application.id)).where(Application.user_id == user.id,  # noqa: E731
                                                                      Application.status == s)) or 0
    tracked = (db.scalar(select(func.count(ApplicationOutcome.id)).where(ApplicationOutcome.user_id == user.id)) or 0) > 0

    def apps_with(kinds: tuple[str, ...]) -> int | None:
        if not tracked:
            return None
        return db.scalar(select(func.count(func.distinct(ApplicationOutcome.application_id))).where(
            ApplicationOutcome.user_id == user.id, ApplicationOutcome.kind.in_(kinds))) or 0

    return {"submitted_awaiting_response": n("submitted"), "acknowledged": n("acknowledged"),
            "interview_invitations": apps_with(("interview_invited", "interview_completed")),
            "rejections": apps_with(("rejected",)),
            "offers": apps_with(("offer", "offer_accepted", "offer_declined")),
            "note": "Counts are applications with at least one recorded outcome of that kind."
                    if tracked else "Record interviews, rejections and offers on the Applications page to see them here."}
