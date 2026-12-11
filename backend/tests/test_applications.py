from datetime import timedelta
import uuid

from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models import Application, AutomationTask
from tests.conftest import auth, make_token
from tests.test_discovery import boards, gh_job, setup_user  # noqa: F401
from tests.test_tailoring import SNAP
from tests.test_matching import approve_profile

EVIDENCE = {"confirmation_url": "https://job-boards.greenhouse.io/acme/jobs/10/confirmation",
            "confirmation_text": "Thank you for applying."}


def _ready(client, boards, prefs=None):
    boards.gh["acme"] = [
        gh_job(10, "Backend Engineer Intern") | {"content": "Requirements\n- Python, Postgres, SQL, REST APIs, Git"},
        gh_job(11, "Python Developer Intern") | {"content": "Requirements\n- Python, SQL, REST APIs, Git"},
    ]
    boards.lever["beta"] = []
    h = setup_user(client, {"automation_enabled": True, **(prefs or {})})
    approve_profile(client, h, SNAP)
    client.post("/api/jobs/discover", headers=h)
    jobs = client.get("/api/jobs?status=resume_generated", headers=h).json()["items"]
    tok = client.post("/api/agent/register", headers=h, json={"agent_name": "laptop"}).json()["token"]
    return h, {"X-Agent-Token": tok}, jobs


def _queue(client, h, job):
    r = client.post("/api/applications/queue", headers=h, json={"job_id": job["id"]})
    assert r.status_code == 201, r.text
    return r.json()


def _claim_first(client, a):
    tasks = client.get("/api/agent/tasks", headers=a).json()
    r = client.post(f"/api/agent/tasks/{tasks[0]['id']}/claim", headers=a)
    assert r.status_code == 200, r.text
    return r.json()


def test_agent_auth(client, boards):
    h, a, _ = _ready(client, boards)
    assert client.get("/api/agent/tasks").status_code == 401
    assert client.get("/api/agent/tasks", headers={"X-Agent-Token": "nope"}).status_code == 401
    assert client.post("/api/agent/heartbeat", headers=a, json={"agent_version": "0.0.1"}).status_code == 426
    hb = client.post("/api/agent/heartbeat", headers=a, json={"agent_version": "0.1.0"}).json()
    assert hb["automation_enabled"] and hb["submit_mode"] == "review"
    agent_id = client.get("/api/agents", headers=h).json()[0]["id"]
    client.delete(f"/api/agents/{agent_id}", headers=h)
    assert client.get("/api/agent/tasks", headers=a).status_code == 401


def test_full_flow_with_evidence_and_idempotent_complete(client, boards):
    h, a, jobs = _ready(client, boards)
    app = _queue(client, h, jobs[0])
    assert app["status"] == "queued"
    assert client.post("/api/applications/queue", headers=h, json={"job_id": jobs[0]["id"]}).status_code == 409

    task = _claim_first(client, a)
    assert task["profile"]["email"] == SNAP.get("contact_details", {}).get("email")
    assert task["job"]["source"] == "greenhouse" and task["submit_mode"] == "review"
    assert client.get(f"/api/agent/tasks/{task['task_id']}/resume", headers=a).content.startswith(b"%PDF")
    # second claim by another agent fails; same agent re-claim is idempotent
    tok2 = client.post("/api/agent/register", headers=h, json={"agent_name": "pc2"}).json()["token"]
    assert client.post(f"/api/agent/tasks/{task['task_id']}/claim", headers={"X-Agent-Token": tok2}).status_code == 409
    assert client.post(f"/api/agent/tasks/{task['task_id']}/claim", headers=a).status_code == 200

    tid = task["task_id"]
    client.post(f"/api/agent/tasks/{tid}/progress", headers=a, json={"stage": "filling"})
    pre = client.post(f"/api/agent/tasks/{tid}/preflight", headers=a).json()
    assert pre["ok"], pre
    # evidence is mandatory
    assert client.post(f"/api/agent/tasks/{tid}/complete", headers=a,
                       json={"idempotency_key": task["idempotency_key"], "confirmation_url": "x", "confirmation_text": ""}).status_code == 422
    body = {"idempotency_key": task["idempotency_key"], **EVIDENCE}
    assert client.post(f"/api/agent/tasks/{tid}/complete", headers=a, json=body).json()["application_status"] == "submitted"
    assert client.post(f"/api/agent/tasks/{tid}/complete", headers=a, json=body).status_code == 200  # retry is safe

    got = client.get(f"/api/applications/{app['id']}", headers=h).json()
    assert got["status"] == "submitted" and got["submission_evidence"]["confirmation_text"] == "Thank you for applying."
    events = [e["to_status"] for e in client.get(f"/api/applications/{app['id']}/events", headers=h).json()]
    assert events == ["queued", "in_progress", "submitted"]
    page = client.get("/api/applications", headers=h).json()
    assert page["submitted_today"] == 1 and page["daily_limit"] == 30

    # manual acknowledgement
    r = client.put(f"/api/applications/{app['id']}/status", headers=h, json={"status": "acknowledged", "note": "Email from Acme"})
    assert r.json()["status"] == "acknowledged"


def test_awaiting_user_then_user_submits_in_agent_browser(client, boards):
    h, a, jobs = _ready(client, boards)
    app = _queue(client, h, jobs[0])
    task = _claim_first(client, a)
    tid = task["task_id"]
    r = client.post(f"/api/agent/tasks/{tid}/awaiting-user", headers=a,
                    json={"kind": "captcha", "reason": "CAPTCHA on the form. Solve it in the agent's browser."})
    assert r.status_code == 200
    got = client.get(f"/api/applications/{app['id']}", headers=h).json()
    assert got["status"] == "awaiting_user_action" and "CAPTCHA" in got["status_reason"]
    body = {"idempotency_key": task["idempotency_key"], **EVIDENCE, "submitted_by": "user_in_agent_browser"}
    assert client.post(f"/api/agent/tasks/{tid}/complete", headers=a, json=body).json()["application_status"] == "submitted"


def test_daily_limit_and_pause(client, boards):
    h, a, jobs = _ready(client, boards, {"daily_limit": 1})
    _queue(client, h, jobs[0])
    _queue(client, h, jobs[1])
    task = _claim_first(client, a)
    client.post(f"/api/agent/tasks/{task['task_id']}/complete", headers=a,
                json={"idempotency_key": task["idempotency_key"], **EVIDENCE})
    nxt = client.get("/api/agent/tasks", headers=a).json()[0]
    r = client.post(f"/api/agent/tasks/{nxt['id']}/claim", headers=a)
    assert r.status_code == 409 and "Daily limit" in r.json()["detail"]

    prefs = client.get("/api/preferences", headers=h).json()
    client.put("/api/preferences", headers=h, json={**prefs, "automation_enabled": False})
    assert client.get("/api/agent/tasks", headers=a).json() == []


def test_preflight_blocks_closed_job(client, boards):
    h, a, jobs = _ready(client, boards)
    _queue(client, h, jobs[0])
    task = _claim_first(client, a)
    with SessionLocal() as db:
        from app.models import Job
        db.get(Job, uuid.UUID(jobs[0]["id"])).is_active = False
        db.commit()
    pre = client.post(f"/api/agent/tasks/{task['task_id']}/preflight", headers=a).json()
    assert not pre["ok"] and "Job is closed" in pre["problems"]


def test_lost_agent_recovery_never_double_submits(client, boards):
    h, a, jobs = _ready(client, boards)
    app1 = _queue(client, h, jobs[0])
    app2 = _queue(client, h, jobs[1])
    t1 = _claim_first(client, a)
    client.post(f"/api/agent/tasks/{t1['task_id']}/progress", headers=a, json={"stage": "filling"})
    t2 = _claim_first(client, a)
    client.post(f"/api/agent/tasks/{t2['task_id']}/preflight", headers=a)  # reached submitting
    with SessionLocal() as db:
        for t in db.query(AutomationTask).all():
            t.lease_expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    page = {x["id"]: x for x in client.get("/api/applications", headers=h).json()["items"]}
    assert page[app1["id"]]["status"] == "queued", "lost before submitting: safe to retry"
    assert page[app2["id"]]["status"] == "awaiting_user_action", "lost while submitting: ask the user"


def test_retryable_failure_then_final_failure(client, boards):
    h, a, jobs = _ready(client, boards)
    app = _queue(client, h, jobs[0])
    for i in range(3):
        task = _claim_first(client, a)
        r = client.post(f"/api/agent/tasks/{task['task_id']}/fail", headers=a, json={"error": "Timeout", "retryable": True})
    assert r.json()["application_status"] == "failed"
    assert client.post(f"/api/applications/{app['id']}/retry", headers=h).json()["status"] == "queued"


def test_expired_task_and_cancel(client, boards):
    h, a, jobs = _ready(client, boards)
    app1 = _queue(client, h, jobs[0])
    app2 = _queue(client, h, jobs[1])
    with SessionLocal() as db:
        t = db.query(AutomationTask).filter_by(application_id=uuid.UUID(app1["id"])).one()
        t.expires_at = utcnow() - timedelta(hours=1)
        db.commit()
    assert client.get(f"/api/applications/{app1['id']}", headers=h).json()["status"] == "queued"
    client.get("/api/applications", headers=h)  # housekeeping
    assert client.get(f"/api/applications/{app1['id']}", headers=h).json()["status"] == "expired"
    assert client.post(f"/api/applications/{app2['id']}/cancel", headers=h).json()["status"] == "failed"
    assert client.get("/api/agent/tasks", headers=a).json() == []


def test_auto_queue_after_discovery(client, boards):
    h, a, _ = _ready(client, boards, {"auto_queue": True})
    assert len(client.get("/api/applications?status=queued", headers=h).json()["items"]) == 2


def test_isolation(client, boards):
    h, a, jobs = _ready(client, boards)
    app = _queue(client, h, jobs[0])
    other = auth(make_token(uuid.uuid4()))
    assert client.get(f"/api/applications/{app['id']}", headers=other).status_code == 404
    tok = client.post("/api/agent/register", headers=other, json={"agent_name": "x"}).json()["token"]
    task = client.get("/api/agent/tasks", headers=a).json()[0]
    assert client.post(f"/api/agent/tasks/{task['id']}/claim", headers={"X-Agent-Token": tok}).status_code in (404, 409)
