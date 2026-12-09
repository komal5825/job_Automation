"""One job format for every source, plus the dedupe key (PRD 5.4)."""
from dataclasses import dataclass, field
from datetime import datetime
from html import unescape
from html.parser import HTMLParser
import hashlib
import re
from urllib.parse import urlsplit, urlunsplit


@dataclass
class NormalizedJob:
    source: str
    source_board: str
    external_job_id: str
    company_name: str
    job_title: str
    job_url: str
    job_description: str = ""
    apply_url: str | None = None
    location: str | None = None
    work_mode: str | None = None  # remote | hybrid | onsite | None (unknown)
    employment_type: str | None = None
    department: str | None = None
    posted_at: datetime | None = None
    source_updated_at: datetime | None = None
    extra: dict = field(default_factory=dict)

    @property
    def dedupe_key(self) -> str:
        return dedupe_key(self.company_name, self.job_title, self.location)


class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(html: str) -> str:
    """Greenhouse sends HTML-escaped HTML: unescape, then strip tags, keeping paragraph breaks."""
    parser = _Text()
    parser.feed(unescape(html or ""))
    lines = (" ".join(l.split()) for l in "".join(parser.parts).splitlines())
    return "\n".join(l for l in lines if l)


def canonical_url(url: str) -> str:
    """Drop query string (tracking params) and fragment; lowercase scheme and host."""
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme.lower() or "https", p.netloc.lower(), p.path.rstrip("/") or "/", "", ""))


def _norm(s: str | None) -> str:
    s = (s or "").lower()
    s = re.sub(r"\b(inc|llc|ltd|pvt|private|limited|corp|co|gmbh)\b\.?", " ", s)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def dedupe_key(company: str, title: str, location: str | None) -> str:
    return hashlib.sha1(f"{_norm(company)}|{_norm(title)}|{_norm(location)}".encode()).hexdigest()


def guess_work_mode(*texts: str | None) -> str | None:
    t = " ".join(x for x in texts if x).lower()
    if "hybrid" in t:
        return "hybrid"
    if "remote" in t:
        return "remote"
    return None
