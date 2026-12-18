"""Deterministic job-description parsing (PRD 9.1: parser first, AI optional)."""
from dataclasses import dataclass, field
import re

from app.services.matching.skills import find_skills

REQ_HEAD = re.compile(r"(requirement|qualification|must[- ]have|what you('ll)? need|what we('re)? looking for|"
                      r"you (will )?have|who you are|skills|eligibility|basic qualifications|minimum qualifications)", re.I)
PREF_HEAD = re.compile(r"(nice[- ]to[- ]have|preferred|bonus|good to have|plus points|desired|preferred qualifications)", re.I)
RESP_HEAD = re.compile(r"(responsibilit|what you('ll)? do|the role|your role|day[- ]to[- ]day|you will|about the job|"
                       r"what you will be doing|key duties)", re.I)
OTHER_HEAD = re.compile(r"(about us|about the company|benefits|perks|why join|our values|equal opportunity|compensation)", re.I)
PREF_INLINE = re.compile(r"\b(nice to have|preferred|is a plus|a plus|bonus|good to have|desirable|familiarity with)\b", re.I)

YEARS = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|–|to)?\s*(\d{1,2})?\s*\+?\s*(?:years?|yrs?)", re.I)
ENTRY = re.compile(r"\b(intern(ship)?|entry[- ]level|fresher|freshers|graduate|new grad|junior|trainee|"
                   r"0\s*(?:-|–|to)\s*[12]\s*(?:years?|yrs?)|campus|apprentice)\b", re.I)
SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|lead|head of|director|architect|manager)\b", re.I)

DEGREE_LEVELS = [
    (4, re.compile(r"\b(ph\.?d|doctorate)\b", re.I)),
    (3, re.compile(r"\b(master'?s?|m\.?\s?s\b|m\.?\s?tech|m\.?\s?sc|mba|mca|m\.?e\b|post[- ]?graduate)", re.I)),
    (2, re.compile(r"\b(bachelor'?s?|b\.?\s?s\b|b\.?\s?a\b|b\.?\s?tech|b\.?\s?e\b|b\.?\s?sc|bca|b\.?\s?com|undergraduate|"
                   r"degree in|university degree|graduate degree|engineering degree)", re.I)),
    (1, re.compile(r"\b(diploma)\b", re.I)),
]
EQUIVALENT = re.compile(r"or equivalent|equivalent (practical |work )?experience|or related experience", re.I)

AUTH = re.compile(r"(must be (legally )?(authori[sz]ed|eligible) to work in ([A-Z][\w .]+?)(?:[.,;\n]|$)|"
                  r"(no|not able to|unable to|cannot|will not|don't|do not) (provide |offer )?(visa )?sponsor(ship)?|"
                  r"sponsorship (is )?not (available|provided)|without (the need for )?(visa )?sponsorship)", re.I)
LOCATION_REQ = re.compile(r"(must (be based|reside|live|be located) in|candidates (must|should) be (based|located) in|"
                          r"only (accepting|considering) (candidates|applicants) (from|in|based in))\s+([A-Z][\w ,.-]{1,60}?)(?:[.;\n(]|$)", re.I)
LICENSE = re.compile(r"\b(security clearance|active clearance|(valid|professional) licen[cs]e|cpa\b|bar admission|"
                     r"driver'?s licen[cs]e|chartered accountant)", re.I)


@dataclass
class ParsedJD:
    required_skills: set[str]
    preferred_skills: set[str]
    all_skills: set[str]
    min_years: float | None
    max_years: float | None
    is_entry_level: bool
    is_senior: bool
    degree_level: int  # 0 none stated, 1 diploma, 2 bachelor, 3 master, 4 phd
    degree_equivalent_ok: bool
    responsibilities_text: str
    work_auth: list[str] = field(default_factory=list)  # raw sentences
    location_requirement: str | None = None
    licenses: list[str] = field(default_factory=list)


def _sections(text: str) -> dict[str, list[str]]:
    out = {"required": [], "preferred": [], "resp": [], "other": [], "none": []}
    current = "none"
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        # A heading is short, has few words, and isn't a sentence or bullet.
        short = (len(s) <= 50 and len(s.split()) <= 6 and not s.endswith(".")
                 and not re.match(r"^[-•*·▪●◦]", s)) or (s.endswith(":") and len(s) <= 60)
        if short and PREF_HEAD.search(s):
            current = "preferred"
            continue
        if short and RESP_HEAD.search(s):
            current = "resp"
            continue
        if short and OTHER_HEAD.search(s):
            current = "other"
            continue
        if short and REQ_HEAD.search(s):
            current = "required"
            continue
        out[current].append(s)
    return out


def _duties(resp_lines: list[str], body: str) -> str:
    """Duties text for similarity. A very short duties section says too little to compare, so use the whole description."""
    resp = "\n".join(resp_lines)
    return resp if len(re.findall(r"[a-z]{3,}", resp.lower())) >= 25 else body


def parse_jd(title: str, text: str, extra_terms: list[str] | None = None) -> ParsedJD:
    sec = _sections(text)
    body = "\n".join(sec["required"] + sec["preferred"] + sec["resp"] + sec["none"])

    pref_lines = sec["preferred"] + [l for l in sec["required"] + sec["none"] + sec["resp"] if PREF_INLINE.search(l)]
    req_lines = [l for l in sec["required"] if not PREF_INLINE.search(l)]
    if not req_lines:  # no explicit requirements section: treat everything not marked preferred as required
        req_lines = [l for l in sec["none"] + sec["resp"] if not PREF_INLINE.search(l)]

    preferred = find_skills("\n".join(pref_lines), extra_terms)
    required = find_skills(title + "\n" + "\n".join(req_lines), extra_terms) - preferred
    all_skills = required | preferred | find_skills(body, extra_terms)

    req_text = "\n".join(sec["required"] or sec["none"] + sec["resp"])
    years = [(int(a), int(b) if b else None) for a, b in YEARS.findall(req_text) if int(a) <= 20]
    min_years = min((a for a, _ in years), default=None)
    max_years = max((b for _, b in years if b), default=None)

    degree = 0
    for level, rx in DEGREE_LEVELS:
        if rx.search(req_text):
            degree = level
            break

    full = f"{title}\n{text}"
    loc = LOCATION_REQ.search(full)
    return ParsedJD(
        required_skills=required, preferred_skills=preferred, all_skills=all_skills,
        min_years=min_years, max_years=max_years,
        is_entry_level=bool(ENTRY.search(title)) or (min_years is not None and min_years <= 1)
                       or bool(re.search(r"\b(fresher|entry[- ]level|new grad)", text, re.I)),
        is_senior=bool(SENIOR.search(title)),
        degree_level=degree, degree_equivalent_ok=bool(EQUIVALENT.search(req_text)),
        responsibilities_text=_duties(sec["resp"], body),
        work_auth=[m.group(0).strip() for m in AUTH.finditer(full)],
        location_requirement=loc.group(loc.lastindex).strip() if loc else None,
        licenses=sorted({m.group(0).lower() for m in LICENSE.finditer(text)}),
    )
