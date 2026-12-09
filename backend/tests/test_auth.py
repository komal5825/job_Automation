from tests.conftest import auth, make_token


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_missing_token_rejected(client):
    assert client.get("/api/auth/me").status_code == 401


def test_bad_token_rejected(client):
    assert client.get("/api/auth/me", headers=auth("garbage")).status_code == 401


def test_expired_token_rejected(client):
    assert client.get("/api/auth/me", headers=auth(make_token(exp_offset=-10))).status_code == 401


def test_me_creates_user(client):
    r = client.get("/api/auth/me", headers=auth(make_token(email="k@example.com")))
    assert r.status_code == 200
    assert r.json()["email"] == "k@example.com"
