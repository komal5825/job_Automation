from datetime import date
import json
from pathlib import Path
import uuid

from app.services.matching.candidate import build_candidate, parse_month
from app.services.matching.engine import score_job
from app.services.matching.evaluate import evaluate
from app.services.matching.jd import parse_jd
from app.services.matching.skills import expand, find_skills
from tests.conftest import auth, make_token
from tests.test_discovery import boards, gh_job, setup_user  # noqa: F401  (fixture)

CASES = Path(__file__).parent / "data" / "match_cases.json"
FRESHER = json.loads(CASES.read_text())["candidates"]["fresher_backend"]
TODAY = date(2026, 12, 9)


def test_labelled_examples_all_pass():
    rows = evaluate(str(CASES), TODAY)
    bad = [(r["id"], r["expected"], r["got"], r["reasons"]) for r in rows if not r["ok"]]
    assert not bad


def test_skill_detection_avoids_false_hits():
    assert find_skills("We go to market fast and do R&D") == set()
    assert {"Go", "Kubernetes", "PostgreSQL"} <= find_skills("Golang services on k8s with Postgres")
    assert {"C++", "C#", "Node.js"} <= find_skills("C++, C# and node.js")
    assert "SQL" in expand({"PostgreSQL"}) and "JavaScript" in expand({"Next.js"})


def test_jd_sections_and_years():
    jd = parse_jd("Data Engineer", "Requirements\n- 3+ years with Spark and SQL\n- Bachelor's degree\n"
                                   "Nice to have\n- Airflow is a plus")
    assert jd.required_skills == {"Spark", "SQL"} and "Airflow" in jd.preferred_skills
    assert jd.min_years == 3 and jd.degree_level == 2 and not jd.is_entry_level


def test_candidate_years_and_dates():
    assert parse_month("06/2023", TODAY) == date(2023, 6, 1)
    assert parse_month("Present", TODAY) == TODAY
    c = build_candidate({"experience": [
        {"company": "A", "title": "Engineer", "start_date": "Jan 2022", "end_date": "Dec 2023"},
        {"company": "B", "title": "Intern", "start_date": "Jun 2021", "end_date": "Aug 2021"}]}, TODAY)
    assert c.years == 2.0 and c.intern_years == 0.2


def test_fresher_not_penalized_on_entry_level():
    jd = parse_jd("Graduate Engineer", "Requirements\n- Python, SQL\n- Freshers welcome")
    r = score_job(jd, build_candidate(FRESHER, TODAY))
    assert r.breakdown["experience"]["score"] == 100
    assert r.eligibility == "eligible"


def test_hard_gate_overrides_high_score():
    jd = parse_jd("Software Engineer", "Requirements\n- Python, SQL, React, Git\n- Must be based in Chennai.")
    r = score_job(jd, build_candidate(FRESHER, TODAY))
    assert r.score >= 70 and r.eligibility == "skipped"
    assert any(g.name == "location" and g.result == "fail" for g in r.gates)


def test_threshold_is_configurable():
    jd = parse_jd("Backend Engineer", "Requirements\n- Python, SQL, Kafka, Scala")
    c = build_candidate(FRESHER, TODAY)
    assert score_job(jd, c, threshold=95).eligibility == "skipped"
    assert score_job(jd, c, threshold=10).eligibility == "eligible"


# ------------------------------------------------------------------ API flow

def approve_profile(client, h, profile=FRESHER):
    body = {k: v for k, v in profile.items() if k != "full_name"} | {"full_name": "Test"}
    assert client.put("/api/profile", headers=h, json=body).status_code == 200
    assert client.post("/api/profile/approve", headers=h).status_code == 200


def test_matching_requires_approved_profile(client, boards):
    h = setup_user(client)
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["stats"].get("awaiting_profile_approval") == 1
    assert client.post("/api/jobs/analyze-pending", headers=h).status_code == 409
    approve_profile(client, h)
    counts = client.post("/api/jobs/analyze-pending", headers=h).json()
    assert sum(counts.values()) == 6


def test_discovery_auto_matches_and_review_flow(client, boards):
    boards.gh["acme"] = [
        gh_job(10, "Backend Engineer Intern") | {"content": "Requirements\n- Python, SQL, REST APIs, Git"},
        gh_job(11, "Junior Backend Developer") | {"content": "Requirements\n- Python, FastAPI, SQL\n- Must be legally authorized to work in Germany."},
        gh_job(12, "Senior Platform Engineer") | {"content": "Requirements\n- 8+ years with Go, Kafka, Kubernetes"},
    ]
    boards.lever["beta"] = []
    h = setup_user(client)
    approve_profile(client, h)
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["stats"]["eligible"] == 1 and run["stats"]["needs_review"] == 1 and run["stats"]["skipped"] == 1
    assert run["stats"]["resumes_generated"] == 1

    page = client.get("/api/jobs?status=eligible,resume_generated", headers=h).json()
    job = page["items"][0]
    assert job["job_title"] == "Backend Engineer Intern" and job["match_score"] >= 70
    m = client.get(f"/api/jobs/{job['id']}/match", headers=h).json()
    assert set(m["score_breakdown"]) == {"required_skills", "experience", "technical_skills", "responsibilities", "education"}
    assert sum(b["weight"] for b in m["score_breakdown"].values()) == 100
    assert m["model_version"].startswith("match-v1") and m["profile_version"] == 1
    assert "Not an employer's ATS score" in m["disclaimer"]

    senior = client.get("/api/jobs?status=skipped", headers=h).json()["items"][0]
    r = client.post(f"/api/jobs/{senior['id']}/review", headers=h, json={"decision": "eligible"})
    assert r.status_code == 409, "a click must not override a failed hard requirement"

    review = client.get("/api/jobs?status=needs_review", headers=h).json()["items"][0]
    r = client.post(f"/api/jobs/{review['id']}/review", headers=h, json={"decision": "eligible", "feedback": "good_match"})
    assert r.status_code == 200 and r.json()["user_decision"] == "eligible"
    counts = client.get("/api/jobs", headers=h).json()["counts"]
    assert counts["resume_generated"] == 1 and counts["eligible"] == 1

    # Re-analysis appends a new result and is visible as the latest
    first = client.get(f"/api/jobs/{job['id']}/match", headers=h).json()["id"]
    again = client.post(f"/api/jobs/{job['id']}/analyze", headers=h).json()
    assert again["id"] != first


def test_match_isolated_between_users(client, boards):
    a = setup_user(client)
    approve_profile(client, a)
    client.post("/api/jobs/discover", headers=a)
    jid = client.get("/api/jobs?status=eligible,resume_generated", headers=a).json()["items"]
    any_id = jid[0]["id"] if jid else client.get("/api/jobs?status=skipped", headers=a).json()["items"][0]["id"]
    b = auth(make_token(uuid.uuid4()))
    assert client.get(f"/api/jobs/{any_id}/match", headers=b).status_code == 404
    assert client.post(f"/api/jobs/{any_id}/analyze", headers=b).status_code == 404


def test_short_duties_section_falls_back_to_whole_description():
    jd = parse_jd("Backend Engineer Intern",
                  "About the role\nBuild payment APIs.\n\nRequirements\n- Python, SQL, REST APIs, Git\n- Experience with FastAPI and PostgreSQL")
    assert "FastAPI" in jd.responsibilities_text
    r = score_job(jd, build_candidate(FRESHER, TODAY))
    assert r.breakdown["responsibilities"]["score"] > 0
