"""Fact check for generated text (PRD 5.6 'must not'): no new skills, numbers, employers or credentials."""
import re

from app.services.matching.skills import expand, find_skills

NUM = re.compile(r"\d+(?:[.,]\d+)?\s*%?")
CLAIM_WORDS = re.compile(r"\b(certified|certification|award|awarded|patent|published|phd|master'?s|led a team of|"
                         r"managed a team|years of experience)\b", re.I)


def unsupported(text: str, facts_text: str, allowed_skills: set[str]) -> list[str]:
    """Return problems found in `text` that aren't supported by `facts_text` / `allowed_skills`."""
    problems = []
    facts_lower = facts_text.lower()
    allowed = expand(allowed_skills)
    for skill in find_skills(text) - allowed:
        problems.append(f"mentions skill not in your profile: {skill}")
    fact_nums = {n.strip().replace(",", "") for n in NUM.findall(facts_text)}
    for n in NUM.findall(text):
        if n.strip().replace(",", "") not in fact_nums:
            problems.append(f"number not in your profile: {n.strip()}")
    for m in CLAIM_WORDS.finditer(text):
        if m.group(0).lower() not in facts_lower:
            problems.append(f"claim not in your profile: '{m.group(0)}'")
    return problems
