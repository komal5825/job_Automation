"""Check the matcher against labelled examples (PRD Phase 4: test against real-world examples).

Usage: python -m app.services.matching.evaluate path/to/cases.json
"""
import json
import sys
from datetime import date

from app.services.matching.candidate import build_candidate
from app.services.matching.engine import score_job
from app.services.matching.jd import parse_jd


def evaluate(path: str, today: date | None = None) -> list[dict]:
    data = json.load(open(path))
    out = []
    for case in data["cases"]:
        cand = build_candidate(data["candidates"][case["candidate"]], today)
        jd = parse_jd(case["title"], case["description"], cand.raw_skill_terms)
        r = score_job(jd, cand)
        out.append({"id": case["id"], "expected": case["expected"], "got": r.eligibility, "score": r.score,
                    "ok": r.eligibility == case["expected"], "reasons": r.reasons})
    return out


def main() -> int:
    rows = evaluate(sys.argv[1] if len(sys.argv) > 1 else "tests/data/match_cases.json")
    for r in rows:
        print(f"{'OK ' if r['ok'] else 'BAD'} {r['id']:<24} score={r['score']:>3} expected={r['expected']:<13} got={r['got']}")
        if not r["ok"]:
            print("      " + "; ".join(r["reasons"]))
    pos = [r for r in rows if r["expected"] == "eligible"]
    fp = sum(r["got"] == "eligible" and r["expected"] != "eligible" for r in rows)
    fn = sum(r["got"] != "eligible" for r in pos)
    print(f"\naccuracy {sum(r['ok'] for r in rows)}/{len(rows)}  false positives {fp}  false negatives {fn}")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
