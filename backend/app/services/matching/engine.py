"""Job-fit scoring (PRD 5.5). Deterministic weighted score + independent hard gates.

The score is an internal job-fit estimate, NOT an employer ATS score.
"""
from dataclasses import asdict, dataclass, field
import re

from app.services.matching.candidate import Candidate
from app.services.matching.jd import ParsedJD
from app.services.matching.semantic import similarity

ENGINE_VERSION = "match-v1"
WEIGHTS = {"required_skills": 30, "experience": 25, "technical_skills": 20, "responsibilities": 15, "education": 10}
DEFAULT_THRESHOLD = 70


@dataclass
class Gate:
    name: str
    result: str  # pass | fail | unknown
    detail: str


@dataclass
class MatchResult:
    score: int
    breakdown: dict
    gates: list[Gate]
    eligibility: str  # eligible | skipped | needs_review
    matching_skills: list[str]
    missing_skills: list[str]
    reasons: list[str]
    model_version: str
    jd_summary: dict = field(default_factory=dict)

    def gates_dict(self) -> list[dict]:
        return [asdict(g) for g in self.gates]


def _ratio(have: set[str], need: set[str]) -> float:
    return len(have & need) / len(need) if need else 0.0


def _experience(jd: ParsedJD, c: Candidate) -> tuple[float, str]:
    relevant_extras = c.intern_years > 0 or c.n_projects > 0
    if not jd.min_years:
        if jd.is_senior:
            return min(1.0, c.years / 5), f"Senior role, no years stated; profile shows {c.years} years"
        if c.years >= 1:
            return 1.0, f"{c.years} years of experience"
        # Fresher rule: projects and internships count; lack of jobs is not disqualifying.
        if c.intern_years > 0 or c.n_projects >= 2:
            return 1.0, "No experience required; internships/projects count"
        return (0.8 if c.n_projects else 0.6), "No experience required; few projects or internships listed"
    effective = c.years
    if jd.is_entry_level or jd.min_years <= 1:
        effective += 0.5 * c.intern_years
        if relevant_extras:
            effective = max(effective, jd.min_years * 0.8)
    score = min(1.0, effective / jd.min_years)
    return score, f"Asks for {jd.min_years:g}+ years; profile shows {c.years} (+{c.intern_years} internship)"


def _education(jd: ParsedJD, c: Candidate) -> tuple[float, str]:
    names = {0: "none stated", 1: "diploma", 2: "bachelor's", 3: "master's", 4: "PhD"}
    if jd.degree_level == 0:
        return 1.0, "No degree requirement found"
    if not c.has_education:
        return 0.5, f"Asks for {names[jd.degree_level]}; no education in profile"
    if c.degree_level >= jd.degree_level:
        return 1.0, f"Asks for {names[jd.degree_level]}; you have {names[c.degree_level]}"
    if jd.degree_equivalent_ok:
        return 0.7, f"Asks for {names[jd.degree_level]} or equivalent experience"
    return (0.4 if c.degree_level == jd.degree_level - 1 else 0.0), \
        f"Asks for {names[jd.degree_level]}; profile shows {names[c.degree_level]}"


def _gates(jd: ParsedJD, c: Candidate) -> list[Gate]:
    gates = []
    wa = c.work_authorization or {}
    mine = (wa.get("country") or "").strip().lower()
    offers_no_sponsorship = any("sponsor" in x.lower() for x in jd.work_auth)
    country_mismatch = False
    for sentence in jd.work_auth:
        if "sponsor" in sentence.lower():
            continue
        m = re.search(r"work in (?:the )?(.+)$", sentence, re.I)
        country = (m.group(1) if m else "").strip(" .").lower()
        if not mine or wa.get("authorized") is None or not country:
            res = "unknown"
        elif country in mine or mine in country:
            res = "pass" if wa["authorized"] else "fail"
        else:
            # Authorized elsewhere. Without sponsorship this role is out of reach; otherwise ask.
            country_mismatch = True
            res = "fail" if offers_no_sponsorship else "unknown"
        gates.append(Gate("work_authorization", res, f'Job says: "{sentence}"'))
    for sentence in jd.work_auth:
        if "sponsor" not in sentence.lower():
            continue
        need = wa.get("requires_sponsorship")
        if country_mismatch:
            res = "fail"
        else:
            res = "unknown" if need is None else ("fail" if need else "pass")
        gates.append(Gate("visa_sponsorship", res, f'Job says: "{sentence}"'))

    if jd.location_requirement:
        req = jd.location_requirement.lower()
        mine = [x.lower() for x in [c.location, *c.preferred_locations] if x]
        if not mine:
            res = "unknown"
        else:
            res = "pass" if any(req in m or m in req or req.split(",")[0].strip() in m for m in mine) else "fail"
        gates.append(Gate("location", res, f"Must be based in {jd.location_requirement}"))

    for lic in jd.licenses:
        key = lic.split()[-1].rstrip("s")
        res = "pass" if key in c.certifications_text or lic in c.certifications_text else "unknown"
        gates.append(Gate("license", res, f"Requires {lic}"))

    if not jd.is_entry_level and jd.min_years and jd.min_years >= 3 and c.years < jd.min_years / 2:
        gates.append(Gate("experience_gap", "fail",
                          f"Requires {jd.min_years:g}+ years; profile shows {c.years}"))
    return gates


def score_job(jd: ParsedJD, c: Candidate, threshold: int = DEFAULT_THRESHOLD) -> MatchResult:
    reasons: list[str] = []
    have = c.listed_skills

    req = jd.required_skills or jd.all_skills
    if req:
        req_score, req_note = _ratio(have, req), f"{len(have & req)} of {len(req)} required skills"
    else:
        req_score, req_note = 0.5, "No specific skills found in the description"

    if jd.all_skills:
        evidence = c.demonstrated_skills | (have & c.demonstrated_skills)
        tech_score = 0.6 * _ratio(have, jd.all_skills) + 0.4 * _ratio(evidence, jd.all_skills)
        tech_note = f"{len(have & jd.all_skills)} of {len(jd.all_skills)} skills listed, " \
                    f"{len(evidence & jd.all_skills)} shown in experience/projects"
    else:
        tech_score, tech_note = 0.5, "No technical skills found in the description"

    exp_score, exp_note = _experience(jd, c)
    resp_score, sim_name = similarity(jd.responsibilities_text, c.text) if c.text else (0.0, "none")
    edu_score, edu_note = _education(jd, c)

    parts = {
        "required_skills": (req_score, req_note),
        "experience": (exp_score, exp_note),
        "technical_skills": (tech_score, tech_note),
        "responsibilities": (resp_score, f"Similarity of your experience to the duties ({sim_name})"),
        "education": (edu_score, edu_note),
    }
    breakdown = {k: {"score": round(v * 100), "weight": WEIGHTS[k], "points": round(v * WEIGHTS[k], 1), "detail": d}
                 for k, (v, d) in parts.items()}
    total = round(sum(b["points"] for b in breakdown.values()))

    gates = _gates(jd, c)
    failed = [g for g in gates if g.result == "fail"]
    unknown = [g for g in gates if g.result == "unknown"]
    matching = sorted(have & jd.all_skills)
    missing = sorted(req - have)

    if failed:
        eligibility = "skipped"
        reasons += [f"Hard requirement not met: {g.detail}" for g in failed]
    elif total < threshold:
        eligibility = "skipped"
        reasons.append(f"Score {total} is below your threshold of {threshold}")
    elif unknown:
        eligibility = "needs_review"
        reasons += [f"Please confirm: {g.detail}" for g in unknown]
    else:
        eligibility = "eligible"
        reasons.append(f"Score {total} meets your threshold of {threshold}")
    if missing:
        reasons.append("Missing: " + ", ".join(missing[:8]))
    if jd.is_entry_level and c.years == 0:
        reasons.append("Entry-level role: projects and internships counted")

    return MatchResult(
        score=total, breakdown=breakdown, gates=gates, eligibility=eligibility,
        matching_skills=matching, missing_skills=missing, reasons=reasons,
        model_version=f"{ENGINE_VERSION}+{sim_name}",
        jd_summary={"required_skills": sorted(jd.required_skills), "preferred_skills": sorted(jd.preferred_skills),
                    "min_years": jd.min_years, "entry_level": jd.is_entry_level, "degree_level": jd.degree_level},
    )
