"""Resume -> structured profile extraction behind one interface (PRD 9.2).

Two implementations:
- HeuristicExtractor: regex + section headings, no AI, works everywhere.
- OllamaExtractor: local LLM with a JSON schema, then a grounding check that drops anything
  not found in the resume text (PRD 9.3: never invent). Falls back to heuristic on error.
"""
from __future__ import annotations

import logging
import re
from typing import Protocol

import httpx

from app.core.config import get_settings
from app.schemas.resume import ProfileDraft

log = logging.getLogger(__name__)

FIELDS = ("full_name", "contact_details", "location", "experience_summary", "education",
          "experience", "skills", "projects", "certifications", "links")


class Extraction:
    def __init__(self, name: str, draft: ProfileDraft, confidence: dict[str, str], warnings: list[str]):
        self.name, self.draft, self.confidence, self.warnings = name, draft, confidence, warnings


class ResumeExtractor(Protocol):
    name: str

    def extract(self, text: str) -> Extraction: ...


# ---------------------------------------------------------------- heuristic

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4,5}")
URL = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com|gitlab\.com|behance\.net|[\w-]+\.(?:dev|io|me))/?[^\s|,]*", re.I)
YEAR = re.compile(r"(?:19|20)\d{2}")
MONTH = r"(?:\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)"
DATE_RANGE = re.compile(
    rf"({MONTH}?(?:19|20)\d{{2}})\s*(?:-|–|—|to)\s*({MONTH}?(?:19|20)\d{{2}}|present|current|now)", re.I)
BULLET = re.compile(r"^[\-•*·▪●◦]\s*")

SECTIONS = {
    "summary": ("summary", "professional summary", "objective", "career objective", "profile", "about me"),
    "education": ("education", "academic background", "academics", "educational qualification", "qualifications"),
    "experience": ("experience", "work experience", "professional experience", "employment", "employment history",
                   "internship", "internships", "work history"),
    "skills": ("skills", "technical skills", "key skills", "core skills", "skills & tools", "technologies", "tech stack"),
    "projects": ("projects", "academic projects", "personal projects", "key projects"),
    "certifications": ("certifications", "certificates", "certification", "courses", "licenses & certifications"),
}
HEADING_LOOKUP = {h: key for key, names in SECTIONS.items() for h in names}

INSTITUTION = re.compile(r"\b(universit|college|institute|school|iit|nit|iiit|academy|vidyalaya)", re.I)
DEGREE = re.compile(
    r"\b(b\.?\s?tech|b\.?\s?e\b|m\.?\s?tech|bachelor|master|mba|b\.?\s?sc|m\.?\s?sc|bca|mca|b\.?\s?com|"
    r"diploma|ph\.?\s?d|12th|10th|hsc|ssc|class (?:x|xii))", re.I)


def _heading(line: str) -> str | None:
    clean = line.strip().strip(":").strip().lower()
    if len(clean) > 40:
        return None
    return HEADING_LOOKUP.get(clean)


def _split_sections(lines: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    header, sections, current = [], {}, None
    for line in lines:
        key = _heading(line)
        if key:
            current = key
            sections.setdefault(key, [])
        elif current:
            sections[current].append(line)
        else:
            header.append(line)
    return header, sections


def _skills(lines: list[str]) -> list[str]:
    out, seen = [], set()
    for line in lines:
        line = BULLET.sub("", line)
        if ":" in line:
            line = line.split(":", 1)[1]
        for part in re.split(r"[,|;•·/]|\s{2,}", line):
            s = part.strip(" .-\t")
            if 1 < len(s) <= 40 and s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
    return out


def _education(lines: list[str]) -> list[dict]:
    entries: list[dict] = []
    for line in lines:
        text = BULLET.sub("", line)
        years = YEAR.findall(text)
        if INSTITUTION.search(text) or (DEGREE.search(text) and not entries):
            entries.append({"institution": text, "degree": None})
        if not entries:
            continue
        e = entries[-1]
        if DEGREE.search(text) and e.get("degree") is None:
            e["degree"] = text
            if e["institution"] == text:  # degree and institution on one line
                parts = re.split(r",| - | \| | at ", text, maxsplit=1)
                if len(parts) == 2:
                    e["degree"], e["institution"] = (parts if DEGREE.search(parts[0]) else parts[::-1])
        if years:
            e["start_date"] = e.get("start_date") or (years[0] if len(years) > 1 else None)
            e["end_date"] = years[-1]
        m = re.search(r"(cgpa|gpa|percentage|%)[:\s]*([\d.]+%?)|([\d.]+\s*(?:cgpa|%))", text, re.I)
        if m:
            e["grade"] = m.group(0)
    for e in entries:
        e["institution"] = YEAR.sub("", DATE_RANGE.sub("", e["institution"])).strip(" ,|-–()")
    return [e for e in entries if e["institution"]]


def _experience(lines: list[str]) -> list[dict]:
    entries: list[dict] = []
    for i, line in enumerate(lines):
        rng = DATE_RANGE.search(line)
        if rng and not BULLET.match(line):
            head = DATE_RANGE.sub("", line).strip(" ,|-–()")
            if not head and i > 0:
                head = lines[i - 1]
            parts = [p.strip() for p in re.split(r"\s+at\s+|\s*\|\s*|\s+-\s+|,\s*", head, maxsplit=1) if p.strip()]
            title, company = (parts + ["", ""])[:2]
            entries.append({
                "title": title or head, "company": company or "Unknown",
                "start_date": rng.group(1), "end_date": rng.group(2),
                "is_internship": "intern" in line.lower(), "description": None,
            })
        elif entries and BULLET.match(line):
            d = entries[-1]["description"]
            entries[-1]["description"] = (d + "\n" if d else "") + BULLET.sub("", line)
    return entries


def _projects(lines: list[str]) -> list[dict]:
    projects: list[dict] = []
    for line in lines:
        if BULLET.match(line) and projects:
            d = projects[-1]["description"]
            projects[-1]["description"] = (d + "\n" if d else "") + BULLET.sub("", line)
        elif not BULLET.match(line) and len(line) <= 100:
            name, _, desc = line.partition(":")
            projects.append({"name": name.strip(), "description": desc.strip() or None, "skills": []})
        elif projects:
            projects[-1]["description"] = ((projects[-1]["description"] or "") + " " + line).strip()
    return projects


class HeuristicExtractor:
    name = "heuristic-v1"

    def extract(self, text: str) -> Extraction:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        header, sec = _split_sections(lines)
        warnings: list[str] = []

        email = EMAIL.search(text)
        phone = next((m.group(0).strip() for m in PHONE.finditer("\n".join(header or lines[:8]))
                      if len(re.sub(r"\D", "", m.group(0))) >= 10), None)
        links = []
        for m in URL.finditer(text):
            url = m.group(0).rstrip(".")
            if email and url in email.group(0):
                continue
            label = "LinkedIn" if "linkedin" in url.lower() else "GitHub" if "github" in url.lower() else "Website"
            if not any(l["url"] == url for l in links):
                links.append({"label": label, "url": url if url.startswith("http") else f"https://{url}"})

        name = None
        for line in (header or lines)[:5]:
            words = line.split()
            if (2 <= len(words) <= 4 and not EMAIL.search(line) and not any(c.isdigit() for c in line)
                    and all(w[0].isalpha() for w in words)):
                name = line.title() if line.isupper() else line
                break

        draft = ProfileDraft.model_validate({
            "full_name": name,
            "contact_details": {"email": email.group(0) if email else None, "phone": phone},
            "experience_summary": " ".join(sec.get("summary", [])) or None,
            "education": _education(sec.get("education", [])),
            "experience": _experience(sec.get("experience", [])),
            "skills": _skills(sec.get("skills", [])),
            "projects": _projects(sec.get("projects", [])),
            "certifications": [{"name": BULLET.sub("", l)} for l in sec.get("certifications", [])],
            "links": links,
        })

        conf: dict[str, str] = {}
        for f in FIELDS:
            v = getattr(draft, f)
            empty = not v or (f == "contact_details" and not (v.email or v.phone))
            conf[f] = "missing" if empty else "low"
        if email:
            conf["contact_details"] = "high" if phone else "low"
        if draft.skills and "skills" in sec:
            conf["skills"] = "high"
        if draft.links:
            conf["links"] = "high"
        # Location can't be reliably told apart from other header text: leave for the user.
        conf["location"] = "missing"
        if "experience" in sec and not draft.experience:
            warnings.append("Found an Experience section but couldn't split it into roles. Please add them.")
        if not sec:
            warnings.append("No section headings recognised. Please check every field.")
        return Extraction(self.name, draft, conf, warnings)


# ---------------------------------------------------------------- ollama

PROMPT = """Extract the candidate profile from the resume below as JSON matching the schema.
Rules: copy facts exactly as written; never infer, embellish or add anything not in the text;
use null or [] when a value is absent; keep dates as written; skills are short names only.

RESUME:
{text}"""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9+#]", "", s.lower())


def ground(draft: ProfileDraft, text: str) -> tuple[ProfileDraft, list[str]]:
    """Drop extracted items whose key value does not appear in the resume text."""
    hay = _norm(text)
    warnings: list[str] = []

    def keep(value: str | None, what: str) -> bool:
        if not value or _norm(value) in hay:
            return True
        warnings.append(f"Removed {what} '{value}': not found in resume text")
        return False

    d = draft.model_copy(deep=True)
    if not keep(d.full_name, "name"):
        d.full_name = None
    if d.contact_details.email and not keep(d.contact_details.email, "email"):
        d.contact_details.email = None
    d.skills = [s for s in d.skills if keep(s, "skill")]
    d.education = [e for e in d.education if keep(e.institution, "institution")]
    d.experience = [e for e in d.experience if keep(e.company, "employer")]
    d.certifications = [c for c in d.certifications if keep(c.name, "certification")]
    d.projects = [p for p in d.projects if keep(p.name, "project")]
    return d, warnings


class OllamaExtractor:
    def __init__(self, url: str, model: str, timeout: float = 120):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout
        self.name = f"ollama:{model}"

    def extract(self, text: str) -> Extraction:
        resp = httpx.post(f"{self.url}/api/chat", timeout=self.timeout, json={
            "model": self.model,
            "stream": False,
            "format": ProfileDraft.model_json_schema(),
            "options": {"temperature": 0},
            "messages": [{"role": "user", "content": PROMPT.format(text=text[:20000])}],
        })
        resp.raise_for_status()
        draft = ProfileDraft.model_validate_json(resp.json()["message"]["content"])
        draft, warnings = ground(draft, text)
        conf = {}
        for f in FIELDS:
            v = getattr(draft, f)
            conf[f] = "missing" if not v or (f == "contact_details" and not (v.email or v.phone)) else "high"
        for w in warnings:
            field = {"skill": "skills", "institution": "education", "employer": "experience",
                     "certification": "certifications", "project": "projects"}.get(w.split()[1], "")
            if field:
                conf[field] = "low"
        return Extraction(self.name, draft, conf, warnings)


def extract_profile(text: str) -> Extraction:
    s = get_settings()
    if s.extractor == "ollama":
        try:
            return OllamaExtractor(s.ollama_url, s.ollama_model).extract(text)
        except Exception as exc:  # model down, bad JSON, timeout: fall back, never fail the upload
            log.warning("Ollama extraction failed, using heuristic: %s", type(exc).__name__)
            result = HeuristicExtractor().extract(text)
            result.warnings.insert(0, "Local AI model unavailable; used basic extraction.")
            return result
    return HeuristicExtractor().extract(text)
