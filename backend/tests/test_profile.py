import uuid

from tests.conftest import auth, make_token


def test_profile_404_before_create(client):
    assert client.get("/api/profile", headers=auth(make_token())).status_code == 404


def test_create_update_versioning_and_sources(client):
    h = auth(make_token())
    r = client.put("/api/profile", headers=h, json={
        "full_name": "Komal Test", "skills": ["Python", "SQL"], "source": "resume",
        "education": [{"institution": "XYZ University", "degree": "B.Tech"}],
    })
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["profile_version"] == 1
    assert p["field_sources"] == {"full_name": "resume", "skills": "resume", "education": "resume"}
    assert p["is_approved"] is False

    assert client.post("/api/profile/approve", headers=h).json()["is_approved"] is True

    r = client.put("/api/profile", headers=h, json={"skills": ["Python", "SQL", "FastAPI"]})
    p = r.json()
    assert p["profile_version"] == 2
    assert p["field_sources"]["skills"] == "manual"
    assert p["field_sources"]["full_name"] == "resume"
    assert p["is_approved"] is False, "edits must require re-approval"


def test_users_are_isolated(client):
    a, b = auth(make_token(uuid.uuid4())), auth(make_token(uuid.uuid4()))
    client.put("/api/profile", headers=a, json={"full_name": "A"})
    assert client.get("/api/profile", headers=b).status_code == 404
    client.put("/api/profile", headers=b, json={"full_name": "B"})
    assert client.get("/api/profile", headers=a).json()["full_name"] == "A"


def test_invalid_payload_rejected(client):
    r = client.put("/api/profile", headers=auth(make_token()), json={"education": [{"degree": "no institution"}]})
    assert r.status_code == 422
