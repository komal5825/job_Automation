"""Job board search through the paid Apify Actor agentx/all-jobs-scraper.

Off unless APIFY_TOKEN is set. Every run costs money, so the runner calls this at most once a day per
source and each call carries a result limit and a spend limit.

Several of these boards (LinkedIn, Naukri, Indeed) forbid automated collection in their terms. Using
them is the operator's choice; applications on those sites are never automated (see applications.queue).

A search returns only the top matches, so a job missing from a later search is not treated as closed.
"""
import hashlib
from urllib.parse import urldefrag, urlsplit

import httpx

from app.core.config import get_settings
from app.services.discovery.normalize import NormalizedJob, guess_work_mode, html_to_text
from app.services.discovery.sources import SourceError
from app.services.discovery.website import _date

URL = "https://api.apify.com/v2/acts/agentx~all-jobs-scraper/run-sync-get-dataset-items"
PLATFORMS = ("Naukri.com", "LinkedIn", "Indeed", "foundit", "Glassdoor")  # spelled as the Actor expects
MAX_TITLES = 3
MAX_SOURCES = 3  # per user; each one is billed separately
TYPES = {"fulltime": "Full-time", "parttime": "Part-time"}


def searches(prefs) -> tuple[list[str], str | None]:
    """(titles to search, location). Raises before any money is spent if there is nothing to search."""
    titles = [t.strip() for t in (prefs.preferred_titles if prefs else None) or [] if t.strip()]
    if not titles:
        raise SourceError("Add preferred job titles in Settings so there is something to search for.")
    locations = [x.strip() for x in prefs.locations or [] if x.strip()]
    # The Actor takes one location. With several, search the whole country and let our filters narrow it.
    return titles[:MAX_TITLES], locations[0] if len(locations) == 1 else None


def _web_url(v) -> str | None:
    if not isinstance(v, str) or len(v) > 1000 or urlsplit(v).scheme not in ("http", "https"):
        return None
    return urldefrag(v).url


def _str(v, limit: int) -> str | None:
    return v.strip()[:limit] or None if isinstance(v, str) else None


def _normalize(row: dict, board: str) -> NormalizedJob | None:
    # Query strings are kept: on several boards they identify the job.
    url = _web_url(row.get("platform_url")) or _web_url(row.get("official_url"))
    title, company = _str(row.get("title"), 300), _str(row.get("company_name"), 200)
    if row.get("status") != "success" or not (url and title and company):
        return None
    loc = row.get("location")
    location = (_str(loc.get("raw") if isinstance(loc, dict) else loc, 300)
                or _str(row.get("location_source_text"), 300)
                or ", ".join(x for k in ("city", "region", "country") if (x := _str(row.get(k), 90))) or None)
    native = row.get("source_record_id")
    key = f"{row.get('source_id')}|{native}" if native else url
    kind = _str(row.get("job_type"), 64)
    return NormalizedJob(
        source="apify", source_board=board, external_job_id=hashlib.sha1(key.encode()).hexdigest(),
        company_name=company, job_title=title, job_url=url,
        apply_url=_web_url(row.get("official_url")) or url,
        job_description=html_to_text(row.get("description") or ""), location=location,
        work_mode="remote" if row.get("is_remote") is True else guess_work_mode(location, title),
        employment_type=TYPES.get((kind or "").lower(), kind),
        posted_at=_date(row.get("published_at") or row.get("published_date")),
    )


def search(client: httpx.Client, board: str, prefs) -> list[NormalizedJob]:
    """`board` is "platform|country"."""
    settings = get_settings()
    if not settings.apify_token:
        raise SourceError("Job board search is off: APIFY_TOKEN is not set on the server.")
    platform, country = board.split("|", 1)
    titles, location = searches(prefs)
    limit = max(1, settings.apify_max_results // len(titles))
    jobs: dict[str, NormalizedJob] = {}
    failures = []
    for title in titles:
        body = {"keyword": title, "country": country, "platforms": [platform], "max_results": limit}
        if location and location.lower() != country.lower():
            body["location"] = location
        try:
            r = client.post(URL, json=body, timeout=310,  # the endpoint itself gives up at 300 s
                            params={"maxTotalChargeUsd": round(0.02 + limit * 0.005, 3)},
                            headers={"Authorization": f"Bearer {settings.apify_token}"})
            if r.status_code >= 400:
                raise SourceError(f"Apify returned HTTP {r.status_code}")
            rows = r.json()
            if not isinstance(rows, list):
                raise SourceError("Unexpected response from Apify")
        except httpx.HTTPError as exc:
            failures.append(f"Network error: {type(exc).__name__}")
            continue
        except (ValueError, SourceError) as exc:
            failures.append(str(exc))
            continue
        for row in rows:
            if isinstance(row, dict) and (nj := _normalize(row, board)):
                jobs[nj.external_job_id] = nj
    if len(failures) == len(titles):
        raise SourceError(failures[0])
    return list(jobs.values())
