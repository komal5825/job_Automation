"""Facts about the candidate, derived only from the approved profile."""
from dataclasses import dataclass
from datetime import date
import re

from app.services.matching.jd import DEGREE_LEVELS
from app.services.matching.skills import canonical, expand, find_skills

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_month(s: str | None, today: date, end: bool = False) -> date | None:
    if not s:
        return None
    t = s.strip().lower()
    if t in {"present", "current", "now", "till date", "ongoing"}:
        return today
    year = re.search(r"(19|20)\d{2}", t)
    if not year:
        return None
    y = int(year.group(0))
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", t)
    num = re.search(r"\b(\d{1,2})[/-](?:19|20)\d{2}|(?:19|20)\d{2}[/-](\d{1,2})\b", t)
    if m:
        month = MONTHS[m.group(1)]
    elif num:
        month = int(num.group(1) or num.group(2))
    else:
        month = 12 if end else 1
    return date(y, min(max(month, 1), 12), 1)


@dataclass
class Candidate:
    listed_skills: set[str]       # what the candidate lists (+ implied)
    demonstrated_skills: set[str]  # found in experience / project descriptions
    raw_skill_terms: list[str]
    years: float                   # non-internship experience
    intern_years: float
    n_projects: int
    degree_level: int              # 0 unknown/none
    has_education: bool
    text: str                      # for semantic similarity
    location: str | None
    preferred_locations: list[str]
    work_authorization: dict
    certifications_text: str


def build_candidate(p: dict, today: date | None = None) -> Candidate:
    """`p` is a profile snapshot dict (CandidateProfile fields)."""
    today = today or date.today()
    raw_skills = [s for s in p.get("skills") or [] if isinstance(s, str)]
    exp = p.get("experience") or []
    projects = p.get("projects") or []

    desc_text = "\n".join(
        [f"{e.get('title', '')} {e.get('description') or ''}" for e in exp]
        + [f"{pr.get('name', '')} {pr.get('description') or ''} {' '.join(pr.get('skills') or [])}" for pr in projects]
    )
    listed = {canonical(s) for s in raw_skills} | find_skills(" , ".join(raw_skills))
    demonstrated = expand(find_skills(desc_text, raw_skills))

    years = intern = 0.0
    for e in exp:
        start = parse_month(e.get("start_date"), today)
        end = parse_month(e.get("end_date"), today, end=True) or (today if start else None)
        if not start or not end or end < start:
            continue
        span = ((end.year - start.year) * 12 + end.month - start.month + 1) / 12
        is_intern = e.get("is_internship") or "intern" in (e.get("title") or "").lower()
        if is_intern:
            intern += span
        else:
            years += span

    level = 0
    for ed in p.get("education") or []:
        d = f"{ed.get('degree') or ''} {ed.get('field_of_study') or ''}"
        for lvl, rx in DEGREE_LEVELS:
            if rx.search(d):
                level = max(level, lvl)
                break

    text = "\n".join(filter(None, [p.get("experience_summary"), desc_text, ", ".join(raw_skills)]))
    return Candidate(
        listed_skills=expand(listed | demonstrated), demonstrated_skills=demonstrated, raw_skill_terms=raw_skills,
        years=round(min(years, 40), 1), intern_years=round(intern, 1), n_projects=len(projects),
        degree_level=level, has_education=bool(p.get("education")), text=text,
        location=p.get("location"), preferred_locations=p.get("preferred_locations") or [],
        work_authorization=p.get("work_authorization") or {},
        certifications_text=" ".join(c.get("name", "") for c in p.get("certifications") or []).lower(),
    )
