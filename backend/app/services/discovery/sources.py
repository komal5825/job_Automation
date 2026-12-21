"""Public job-board APIs. Both are documented, unauthenticated feeds meant for listing a company's
open jobs, so discovery from them is permitted (PRD 4.3).

- Greenhouse Job Board API: https://developers.greenhouse.io/job-board
- Lever Postings API: https://github.com/lever/postings-api
"""
from datetime import datetime, timezone
from typing import Protocol

import httpx

from app.core.config import get_settings
from app.services.discovery.normalize import NormalizedJob, canonical_url, guess_work_mode, html_to_text

USER_AGENT = "ATS-System/0.1 (job discovery)"


class SourceError(Exception):
    pass


class BoardNotFound(SourceError):
    pass


def http_client() -> httpx.Client:
    """Overridden in tests with a MockTransport."""
    return httpx.Client(timeout=get_settings().http_timeout, headers={"User-Agent": USER_AGENT},
                        follow_redirects=True)


def _get_json(client: httpx.Client, url: str, params: dict | None = None):
    try:
        r = client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise SourceError(f"Network error: {type(exc).__name__}") from exc
    if r.status_code == 404:
        raise BoardNotFound("Board not found. Check the company's board name.")
    if r.status_code >= 400:
        raise SourceError(f"HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError as exc:
        raise SourceError("Response was not JSON") from exc


def _iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


class Fetcher(Protocol):
    def fetch(self, client: httpx.Client, board: str, company: str, region: str = "us") -> list[NormalizedJob]: ...


class Greenhouse:
    BASE = "https://boards-api.greenhouse.io/v1/boards"

    def fetch(self, client, board, company, region="us"):
        data = _get_json(client, f"{self.BASE}/{board}/jobs", {"content": "true"})
        jobs = []
        for j in data.get("jobs", []):
            loc = (j.get("location") or {}).get("name")
            depts = [d.get("name") for d in j.get("departments") or [] if d.get("name")]
            url = j.get("absolute_url") or f"https://boards.greenhouse.io/{board}/jobs/{j['id']}"
            jobs.append(NormalizedJob(
                source="greenhouse", source_board=board, external_job_id=str(j["id"]),
                company_name=company, job_title=(j.get("title") or "").strip(),
                job_url=canonical_url(url), apply_url=url,
                job_description=html_to_text(j.get("content") or ""),
                location=loc, work_mode=guess_work_mode(loc, j.get("title")),
                department=", ".join(depts) or None,
                posted_at=_iso(j.get("first_published")),
                source_updated_at=_iso(j.get("updated_at")),
            ))
        return jobs


class Lever:
    PAGE = 100
    MODES = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}

    def fetch(self, client, board, company, region="us"):
        host = "https://api.eu.lever.co" if region == "eu" else "https://api.lever.co"
        jobs, skip = [], 0
        while True:
            page = _get_json(client, f"{host}/v0/postings/{board}",
                             {"mode": "json", "skip": skip, "limit": self.PAGE})
            if not isinstance(page, list):
                raise SourceError("Unexpected response shape")
            for p in page:
                jobs.append(self._normalize(p, board, company))
            if len(page) < self.PAGE:
                return jobs
            skip += self.PAGE

    def _normalize(self, p: dict, board: str, company: str) -> NormalizedJob:
        cat = p.get("categories") or {}
        loc = cat.get("location") or ", ".join(cat.get("allLocations") or []) or None
        parts = [p.get("descriptionPlain") or ""]
        for lst in p.get("lists") or []:
            parts.append(f"{lst.get('text', '')}\n{html_to_text(lst.get('content', ''))}")
        parts.append(p.get("additionalPlain") or "")
        created = p.get("createdAt")
        url = p.get("hostedUrl") or f"https://jobs.lever.co/{board}/{p['id']}"
        return NormalizedJob(
            source="lever", source_board=board, external_job_id=str(p["id"]),
            company_name=company, job_title=(p.get("text") or "").strip(),
            job_url=canonical_url(url), apply_url=p.get("applyUrl") or url,
            job_description="\n\n".join(x.strip() for x in parts if x and x.strip()),
            location=loc,
            work_mode=self.MODES.get((p.get("workplaceType") or "").lower()) or guess_work_mode(loc),
            employment_type=cat.get("commitment"),
            department=cat.get("team") or cat.get("department"),
            posted_at=datetime.fromtimestamp(created / 1000, timezone.utc) if isinstance(created, (int, float)) else None,
        )


FETCHERS: dict[str, Fetcher] = {"greenhouse": Greenhouse(), "lever": Lever()}

# Imported last: website.py builds on the names above.
from app.services.discovery.website import Website  # noqa: E402

FETCHERS["website"] = Website()
