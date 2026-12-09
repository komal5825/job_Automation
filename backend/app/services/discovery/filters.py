"""User-controlled filters (PRD 5.3). Unknown job attributes never cause a rejection."""
from datetime import datetime, timedelta, timezone
import re

from app.services.discovery.normalize import NormalizedJob


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#.]+", s.lower()))


def apply_filters(job: NormalizedJob, prefs, now: datetime | None = None) -> list[str]:
    """Return reasons the job fails the user's filters. Empty list = passes."""
    if prefs is None:
        return []
    now = now or datetime.now(timezone.utc)
    reasons = []

    excluded = {c.strip().lower() for c in prefs.excluded_companies or [] if c.strip()}
    if job.company_name.lower() in excluded:
        reasons.append(f"Company {job.company_name} is excluded")

    titles = [t for t in prefs.preferred_titles or [] if t.strip()]
    if titles:
        jw = _words(job.job_title)
        if not any(_words(t) <= jw for t in titles):
            reasons.append("Title doesn't match your preferred titles")

    modes = set(prefs.work_modes or [])
    if modes and job.work_mode and job.work_mode not in modes:
        reasons.append(f"Work mode {job.work_mode} not in your preferences")

    locs = [l.strip().lower() for l in prefs.locations or [] if l.strip()]
    remote_ok = job.work_mode == "remote" and (not modes or "remote" in modes)
    if locs and job.location and not remote_ok and not any(l in job.location.lower() for l in locs):
        reasons.append(f"Location {job.location} not in your preferred locations")

    types = [t.lower() for t in prefs.employment_types or []]
    if types and job.employment_type and not any(t in job.employment_type.lower() for t in types):
        reasons.append(f"Employment type {job.employment_type} not in your preferences")

    posted = job.posted_at or job.source_updated_at
    if prefs.max_age_days and posted and posted < now - timedelta(days=prefs.max_age_days):
        reasons.append(f"Posted more than {prefs.max_age_days} days ago")

    return reasons
