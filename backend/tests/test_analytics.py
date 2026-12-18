from datetime import timedelta
import uuid

from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models import Application
from tests.conftest import auth, make_token
from tests.test_applications import EVIDENCE, _claim_first, _queue, _ready
from tests.test_discovery import boards  # noqa: F401


def test_empty_user_has_zeros_and_unknown_outcomes(client):
    h = auth(make_token())
    o = client.get("/api/analytics/overview", headers=h).json()
    assert o["today"]["submitted"] == 0 and o["needs_you"] == 0 and o["application_totals"] == {}
    assert len(client.get("/api/analytics/daily?days=7", headers=h).json()) == 7
    assert len(client.get("/api/analytics/weekly", headers=h).json()) == 8
    d = client.get("/api/analytics/match-distribution", headers=h).json()
    assert d["analyzed"] == 0 and d["average"] is None and len(d["bins"]) == 10
    r = client.get("/api/analytics/responses", headers=h).json()
    assert r["interview_invitations"] is None and r["rejections"] is None and r["offers"] is None


def test_counts_match_what_happened(client, boards):
    h, a, jobs = _ready(client, boards)
    app1 = _queue(client, h, jobs[0])
    _queue(client, h, jobs[1])
    task = _claim_first(client, a)
    client.post(f"/api/agent/tasks/{task['task_id']}/complete", headers=a,
                json={"idempotency_key": task["idempotency_key"], **EVIDENCE})
    t2 = _claim_first(client, a)
    client.post(f"/api/agent/tasks/{t2['task_id']}/fail", headers=a, json={"error": "Form changed", "retryable": False})

    o = client.get("/api/analytics/overview", headers=h).json()
    t = o["today"]
    assert t["discovered"] == 2 and t["analyzed"] == 2 and t["eligible"] == 2 and t["resumes"] == 2 and t["skipped"] == 0
    assert t["submitted"] == 1 and t["failed"] == 1 and t["pending"] == 0
    assert o["application_totals"] == {"submitted": 1, "failed": 1}

    days = client.get("/api/analytics/daily?days=3", headers=h).json()
    assert days[-1]["submitted"] == 1 and days[0]["submitted"] == 0
    assert sum(w["submitted"] for w in client.get("/api/analytics/weekly", headers=h).json()) == 1

    assert client.get("/api/analytics/platforms", headers=h).json() == [
        {"platform": "greenhouse", "applications": 2, "submitted": 1, "failed": 1}]
    assert client.get("/api/analytics/companies", headers=h).json() == [
        {"company": "Acme", "applications": 2, "submitted": 1}]
    f = client.get("/api/analytics/failures", headers=h).json()
    assert f == [{"status": "failed", "reason": "Form changed", "count": 1}]
    dist = client.get("/api/analytics/match-distribution", headers=h).json()
    assert dist["analyzed"] == 2 and sum(b["count"] for b in dist["bins"]) == 2 and dist["average"] > 0

    client.put(f"/api/applications/{app1['id']}/status", headers=h, json={"status": "acknowledged", "note": "email"})
    r = client.get("/api/analytics/responses", headers=h).json()
    assert r["acknowledged"] == 1 and r["submitted_awaiting_response"] == 0 and r["offers"] is None


def test_yesterday_not_counted_as_today(client, boards):
    h, a, jobs = _ready(client, boards)
    _queue(client, h, jobs[0])
    task = _claim_first(client, a)
    client.post(f"/api/agent/tasks/{task['task_id']}/complete", headers=a,
                json={"idempotency_key": task["idempotency_key"], **EVIDENCE})
    with SessionLocal() as db:
        for ap in db.query(Application).all():
            ap.submission_timestamp = utcnow() - timedelta(days=2)
        db.commit()
    assert client.get("/api/analytics/overview", headers=h).json()["today"]["submitted"] == 0
    days = client.get("/api/analytics/daily?days=5", headers=h).json()
    assert [d["submitted"] for d in days] == [0, 0, 1, 0, 0]


def test_analytics_isolated(client, boards):
    h, a, jobs = _ready(client, boards)
    _queue(client, h, jobs[0])
    other = auth(make_token(uuid.uuid4()))
    assert client.get("/api/analytics/platforms", headers=other).json() == []
    assert client.get("/api/analytics/overview", headers=other).json()["total_jobs"] == 0
