"""Scheduled discovery: by default 09:00, 13:00, 18:00 in each user's time zone (PRD 5.4).

A one-minute tick checks every user's slots, so edits to times or time zone apply without restarts.
A slot runs once (unique user_id+slot); a slot missed by up to 30 minutes (e.g. laptop asleep) still runs.
"""
from datetime import datetime, timedelta, timezone
import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import JobPreferences, JobSource, User
from app.services.discovery.runner import AlreadyRan, run_discovery

log = logging.getLogger(__name__)
CATCH_UP = timedelta(minutes=30)


def due_slots(times: list[str], tz: str, now_utc: datetime) -> list[str]:
    local = now_utc.astimezone(ZoneInfo(tz))
    slots = []
    for t in times:
        hh, mm = map(int, t.split(":"))
        at = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if at <= local < at + CATCH_UP:
            slots.append(f"{at:%Y-%m-%d} {t}")
    return slots


def tick(now_utc: datetime | None = None) -> int:
    now_utc = now_utc or datetime.now(timezone.utc)
    ran = 0
    with SessionLocal() as db:
        rows = db.execute(
            select(User, JobPreferences).join(JobPreferences, JobPreferences.user_id == User.id)
            .where(JobPreferences.discovery_enabled,
                   select(JobSource.id).where(JobSource.user_id == User.id, JobSource.enabled).exists())
        ).all()
        for user, prefs in rows:
            for slot in due_slots(prefs.discovery_times or [], user.timezone, now_utc):
                try:
                    run_discovery(db, user, trigger="schedule", slot=slot)
                    ran += 1
                except AlreadyRan:
                    pass
                except Exception:
                    log.exception("Scheduled discovery failed for a user")
    return ran


def start() -> BackgroundScheduler:
    sched = BackgroundScheduler(timezone="UTC")
    sched.add_job(tick, "interval", minutes=1, id="discovery-tick", max_instances=1, coalesce=True)
    sched.start()
    return sched
