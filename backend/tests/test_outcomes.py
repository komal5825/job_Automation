from datetime import timedelta

from app.db.base import utcnow
from tests.conftest import auth, make_token
from tests.test_applications import EVIDENCE, _claim_first, _queue, _ready
from tests.test_discovery import boards  # noqa: F401


def _submitted(client, boards):
    h, a, jobs = _ready(client, boards)
    app = _queue(client, h, jobs[0])
    task = _claim_first(client, a)
    client.post(f"/api/agent/tasks/{task['task_id']}/complete", headers=a,
                json={"idempotency_key": task["idempotency_key"], **EVIDENCE})
    return h, a, jobs, app


def test_record_list_delete_outcome(client, boards):
    h, _, _, app = _submitted(client, boards)
    url = f"/api/applications/{app['id']}/outcomes"
    when = (utcnow() - timedelta(days=2)).isoformat()
    r = client.post(url, headers=h, json={"kind": "interview_invited", "occurred_at": when, "note": "Phone screen Fri"})
    assert r.status_code == 201 and r.json()["source"] == "manual"
    client.post(url, headers=h, json={"kind": "rejected"})
    rows = client.get(url, headers=h).json()
    assert [o["kind"] for o in rows] == ["interview_invited", "rejected"]
    events = client.get(f"/api/applications/{app['id']}/events", headers=h).json()
    assert [e["event_type"] for e in events if e["event_type"].startswith("outcome")] == ["outcome", "outcome"]
    assert client.delete(f"{url}/{rows[1]['id']}", headers=h).status_code == 204
    assert [o["kind"] for o in client.get(url, headers=h).json()] == ["interview_invited"]


def test_outcome_rules(client, boards):
    h, _, jobs, app = _submitted(client, boards)
    url = f"/api/applications/{app['id']}/outcomes"
    assert client.post(url, headers=h, json={"kind": "bogus"}).status_code == 422
    future = (utcnow() + timedelta(days=2)).isoformat()
    assert client.post(url, headers=h, json={"kind": "offer", "occurred_at": future}).status_code == 422
    queued = _queue(client, h, jobs[1])
    assert client.post(f"/api/applications/{queued['id']}/outcomes", headers=h, json={"kind": "offer"}).status_code == 409
    other = auth(make_token(email="o@example.com"))
    assert client.post(url, headers=other, json={"kind": "offer"}).status_code == 404
    assert client.get(url, headers=other).status_code == 404


def test_analytics_uses_recorded_outcomes(client, boards):
    h, _, _, app = _submitted(client, boards)
    r = client.get("/api/analytics/responses", headers=h).json()
    assert r["interview_invitations"] is None and r["offers"] is None
    url = f"/api/applications/{app['id']}/outcomes"
    client.post(url, headers=h, json={"kind": "interview_invited"})
    client.post(url, headers=h, json={"kind": "interview_completed"})
    client.post(url, headers=h, json={"kind": "offer"})
    r = client.get("/api/analytics/responses", headers=h).json()
    assert r["interview_invitations"] == 1 and r["offers"] == 1 and r["rejections"] == 0
