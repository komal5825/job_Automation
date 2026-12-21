"""Any company careers page. Reads only the schema.org JobPosting data that sites publish for search
engines, on the given page and on the job pages it links to. A site without that data yields no jobs.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urldefrag, urljoin, urlsplit

from app.services.discovery import links
from app.services.discovery.normalize import NormalizedJob, canonical_url, guess_work_mode, html_to_text

MAX_JOB_PAGES = 20

_LD = re.compile(r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.I | re.S)
_HREF = re.compile(r"<a\s[^>]*href=[\"']([^\"']+)[\"']", re.I)
_JOB_PATH = re.compile(r"job|career|opening|position|vacanc", re.I)


def _postings(html: str):
    def walk(node):
        if isinstance(node, list):
            for x in node:
                yield from walk(x)
        elif isinstance(node, dict):
            kind = node.get("@type")
            if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
                yield node
                return
            for x in node.values():
                yield from walk(x)

    for block in _LD.findall(html):
        try:
            data = json.loads(block.strip(), strict=False)
        except (ValueError, RecursionError):
            continue
        yield from walk(data)


def _text(v) -> str | None:
    if isinstance(v, list):
        v = ", ".join(x for x in v if isinstance(x, str))
    return v.strip() if isinstance(v, str) and v.strip() else None


def _location(p: dict) -> str | None:
    places = p.get("jobLocation")
    out = []
    for place in places if isinstance(places, list) else [places]:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, dict):
            parts = [_text(address.get(k)) for k in ("addressLocality", "addressRegion", "addressCountry")]
            out.append(", ".join(x for x in parts if x))
        elif _text(address):
            out.append(_text(address))
    if p.get("jobLocationType") == "TELECOMMUTE":
        out.append("Remote")
    return "; ".join(x for x in out if x)[:300] or None


def _date(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)


class Website:
    def fetch(self, client, board, company, region="us"):
        """`board` is the careers page URL."""
        page_url, html = links._download(client, board)
        jobs: dict[str, NormalizedJob] = {}

        def collect(url: str, text: str):
            for p in _postings(text):
                title = _text(p.get("title"))
                if not title:
                    continue
                link = urljoin(url, _text(p.get("url")) or url)
                if urlsplit(link).scheme not in ("http", "https"):
                    link = url
                location = _location(p)
                key = hashlib.sha1(f"{board}|{canonical_url(link)}|{title}|{location}".encode()).hexdigest()
                jobs[key] = NormalizedJob(
                    source="website", source_board=board, external_job_id=key, company_name=company,
                    job_title=title[:300], job_url=canonical_url(link)[:1000], apply_url=link[:1000],
                    job_description=html_to_text(_text(p.get("description")) or ""), location=location,
                    work_mode=guess_work_mode(location, title),
                    employment_type=(_text(p.get("employmentType")) or "")[:64] or None,
                    posted_at=_date(p.get("datePosted")),
                )

        collect(page_url, html)
        host = urlsplit(page_url).hostname
        found = (urldefrag(urljoin(page_url, h)).url for h in _HREF.findall(html))
        pages = [u for u in dict.fromkeys(found)
                 if u != page_url and urlsplit(u).hostname == host and _JOB_PATH.search(urlsplit(u).path)]
        for url in pages[:MAX_JOB_PAGES]:
            try:
                collect(*links._download(client, url))
            except links.LinkError:
                continue
        return list(jobs.values())
