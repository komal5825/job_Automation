import io
import json
import zipfile

from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models import Application, ApplicationEvent, ApplicationOutcome, DesktopAgent, Job, User
from tests.conftest import auth, make_token
from tests.test_discovery import boards  # noqa: F401
from tests.test_outcomes import _submitted


def _count(model, **kw):
    with SessionLocal() as db:
        q = select(func.count()).select_from(model)
        for k, v in kw.items():
            q = q.where(getattr(model, k) == v)
        return db.scalar(q)


def test_export_contains_data_and_no_secrets(client, boards):
    h, a, jobs, app = _submitted(client, boards)
    client.post(f"/api/applications/{app['id']}/outcomes", headers=h, json={"kind": "offer"})
    r = client.get("/api/account/export", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    data = json.loads(z.read("data.json"))
    assert data["user"]["email"] == "a@example.com"
    assert len(data["applications"]) == 1 and len(data["application_outcomes"]) == 1
    assert data["application_events"] and data["jobs_referenced"]
    assert "token_hash" not in json.dumps(data)
    assert any(n.startswith("files/") for n in z.namelist())


def test_export_is_per_user(client, boards):
    h, *_ = _submitted(client, boards)
    other = auth(make_token(email="o@example.com"))
    data = json.loads(zipfile.ZipFile(io.BytesIO(client.get("/api/account/export", headers=other).content)).read("data.json"))
    assert data["applications"] == [] and data["user"]["email"] == "o@example.com"


def test_delete_requires_email_and_removes_everything(client, boards):
    h, a, jobs, app = _submitted(client, boards)
    other = auth(make_token(email="o@example.com"))
    client.get("/api/auth/me", headers=other)
    assert client.post("/api/account/delete", headers=h, json={"confirm_email": "wrong@example.com"}).status_code == 400
    assert _count(Application) == 1
    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == "a@example.com"))
    assert client.post("/api/account/delete", headers=h, json={"confirm_email": "A@example.com"}).status_code == 204
    assert _count(Application, user_id=uid) == 0 and _count(ApplicationOutcome, user_id=uid) == 0
    assert _count(DesktopAgent, user_id=uid) == 0 and _count(User, id=uid) == 0
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ApplicationEvent)) == 0
    assert _count(Job) > 0  # shared postings stay
    assert _count(User) == 1  # the other user is untouched


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
