"""Job-specific resume content from the approved profile snapshot (PRD 5.6).

Allowed: reorder skills, order projects and bullets by relevance, use the job's wording for a skill you
already have, optionally reword summary/bullets (fact-checked). Never: new skills, employers, dates,
credentials or metrics. Structured facts (names, companies, titles, dates, degrees) are copied verbatim.
"""
from dataclasses import dataclass, field
import json
import logging
import re

import httpx

from app.core.config import get_settings
from app.services.matching.candidate import build_candidate
from app.services.matching.jd import parse_jd
from app.services.matching.semantic import LexicalSimilarity
from app.services.matching.skills import VOCAB, canonical, find_skills
from app.services.tailoring.factcheck import unsupported

log = logging.getLogger(__name__)
VERSION = "tailor-v1"
MAX_PROJECTS = 4
MAX_SKILLS = 20


@dataclass
class Tailored:
    content: dict
    changes: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    generator: str = VERSION


def _bullets(text: str | None) -> list[str]:
    if not text:
        return []
    parts = re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])|;\s+", text)
    return [re.sub(r"^[-•*·▪●◦]\s*", "", p).strip() for p in parts if p and p.strip(" -•")]


def _relevance(text: str, job_skills: set[str], jd_text: str, extra: list[str]) -> float:
    return 2 * len(find_skills(text, extra) & job_skills) + LexicalSimilarity().score(text, jd_text)


def _job_wording(jd_text: str) -> dict[str, str]:
    """canonical skill -> the exact alias the job uses, e.g. 'PostgreSQL' -> 'Postgres' if the JD says Postgres."""
    t = jd_text.lower()
    out = {}
    for canon, aliases in VOCAB.items():
        for a in sorted({canon.lower(), *aliases}, key=len, reverse=True):
            m = re.search(r"(?<![a-z0-9+#.])" + re.escape(a) + r"(?![a-z0-9+#])", t)
            if m and len(a) > 2:
                out[canon] = jd_text[m.start():m.end()]
                break
    return out


def build_content(snapshot: dict, job_title: str, company: str, jd_text: str) -> Tailored:
    cand = build_candidate(snapshot)
    raw_skills = cand.raw_skill_terms
    jd = parse_jd(job_title, jd_text, raw_skills)
    job_skills = jd.all_skills
    changes: list[dict] = []

    # Skills: the job's matches first (required, then preferred), then the rest. Use job wording for same skill.
    wording = _job_wording(jd_text)
    def rank(s: str) -> tuple:
        c = canonical(s)
        return (0 if c in jd.required_skills else 1 if c in job_skills else 2, raw_skills.index(s))
    ordered = sorted(dict.fromkeys(raw_skills), key=rank)[:MAX_SKILLS]
    skills = []
    for s in ordered:
        c = canonical(s)
        shown = wording.get(c, s) if c in VOCAB and wording.get(c, "").lower() != s.lower() and c in job_skills else s
        if shown != s:
            changes.append({"type": "renamed", "source": "skills", "from": s, "to": shown,
                            "why": "Same skill, written the way the job description writes it"})
        skills.append(shown)
    if ordered != raw_skills[:len(ordered)]:
        changes.append({"type": "reordered", "source": "skills", "why": "Skills the job asks for are listed first"})
    if len(raw_skills) > MAX_SKILLS:
        changes.append({"type": "trimmed", "source": "skills", "why": f"Kept {MAX_SKILLS} most relevant skills"})

    # Experience: stays reverse-chronological as given; bullets ordered by relevance.
    experience = []
    for i, e in enumerate(snapshot.get("experience") or []):
        bullets = _bullets(e.get("description"))
        ranked = sorted(bullets, key=lambda b: -_relevance(b, job_skills, jd_text, raw_skills))
        if ranked != bullets:
            changes.append({"type": "reordered", "source": f"experience[{i}]",
                            "why": "Bullets most relevant to the job moved up"})
        experience.append({"company": e.get("company"), "title": e.get("title"), "start_date": e.get("start_date"),
                           "end_date": e.get("end_date"), "bullets": ranked, "source": f"experience[{i}]"})

    # Projects: most relevant first, up to MAX_PROJECTS.
    projects = []
    for i, p in enumerate(snapshot.get("projects") or []):
        text = f"{p.get('name', '')} {p.get('description') or ''} {' '.join(p.get('skills') or [])}"
        projects.append((_relevance(text, job_skills, jd_text, raw_skills), i, p))
    projects.sort(key=lambda x: (-x[0], x[1]))
    if [i for _, i, _ in projects] != sorted(i for _, i, _ in projects):
        changes.append({"type": "reordered", "source": "projects", "why": "Projects most relevant to the job first"})
    if len(projects) > MAX_PROJECTS:
        dropped = [p.get("name") for _, _, p in projects[MAX_PROJECTS:]]
        changes.append({"type": "trimmed", "source": "projects", "why": f"Left out less relevant: {', '.join(dropped)}"})
    project_items = [{"name": p.get("name"), "url": p.get("url"), "bullets": _bullets(p.get("description")),
                      "skills": p.get("skills") or [], "source": f"projects[{i}]"} for _, i, p in projects[:MAX_PROJECTS]]

    contact = snapshot.get("contact_details") or {}
    content = {
        "header": {"name": snapshot.get("full_name"), "email": contact.get("email"), "phone": contact.get("phone"),
                   "location": snapshot.get("location"), "links": snapshot.get("links") or []},
        "target": {"job_title": job_title, "company": company},
        "summary": snapshot.get("experience_summary"),
        "skills": skills,
        "experience": experience,
        "projects": project_items,
        "education": snapshot.get("education") or [],
        "certifications": snapshot.get("certifications") or [],
    }
    return Tailored(content=content, changes=changes)


# ----------------------------------------------------------------- optional AI rewording

PROMPT = """Rewrite parts of a resume for the job below. HARD RULES:
- Use ONLY facts in CANDIDATE FACTS. Do not add skills, tools, numbers, metrics, employers, titles, dates,
  certifications or achievements that are not written there.
- You may rephrase, tighten, and use the job's terminology only for skills the candidate already has.
- If unsure, return the original text unchanged.
Return JSON: {{"summary": string|null, "experience": [{{"index": int, "bullets": [string]}}],
"projects": [{{"index": int, "bullets": [string]}}]}}

JOB: {title} at {company}
{jd}

CANDIDATE FACTS:
{facts}"""


def _facts_text(snapshot: dict) -> str:
    return json.dumps({k: snapshot.get(k) for k in ("experience_summary", "skills", "experience", "projects",
                                                    "education", "certifications")}, ensure_ascii=False)


def apply_rewrite(t: Tailored, snapshot: dict, rewrite: dict) -> None:
    """Accept each rewritten field only if it passes the fact check; otherwise keep the original."""
    facts = _facts_text(snapshot)
    allowed = build_candidate(snapshot).listed_skills

    def accept(source: str, new: str | list[str], old) -> bool:
        text = new if isinstance(new, str) else "\n".join(new)
        problems = unsupported(text, facts, allowed)
        if problems:
            t.warnings.append(f"Kept original {source}: AI rewrite {problems[0]}")
            return False
        if new != old:
            t.changes.append({"type": "reworded", "source": source, "from": old, "to": new,
                              "why": "Reworded for this job (fact-checked)"})
        return True

    if isinstance(rewrite.get("summary"), str) and t.content["summary"]:
        if accept("summary", rewrite["summary"].strip(), t.content["summary"]):
            t.content["summary"] = rewrite["summary"].strip()
    for kind in ("experience", "projects"):
        by_source = {item["source"]: item for item in t.content[kind]}
        for r in rewrite.get(kind) or []:
            item = by_source.get(f"{kind}[{r.get('index')}]")
            bullets = [b for b in (r.get("bullets") or []) if isinstance(b, str) and b.strip()]
            if item and bullets and accept(item["source"], bullets, item["bullets"]):
                item["bullets"] = bullets


def tailor(snapshot: dict, job_title: str, company: str, jd_text: str) -> Tailored:
    t = build_content(snapshot, job_title, company, jd_text)
    s = get_settings()
    if s.tailor != "ollama":
        return t
    try:
        r = httpx.post(f"{s.ollama_url.rstrip('/')}/api/chat", timeout=180, json={
            "model": s.ollama_model, "stream": False, "format": "json", "options": {"temperature": 0.2},
            "messages": [{"role": "user", "content": PROMPT.format(
                title=job_title, company=company, jd=jd_text[:6000], facts=_facts_text(snapshot))}],
        })
        r.raise_for_status()
        apply_rewrite(t, snapshot, json.loads(r.json()["message"]["content"]))
        t.generator = f"{VERSION}+ollama:{s.ollama_model}"
    except Exception as exc:
        log.warning("AI rewording failed, using deterministic tailoring: %s", type(exc).__name__)
        t.warnings.append("Local AI model unavailable; resume was reordered but not reworded.")
    return t
