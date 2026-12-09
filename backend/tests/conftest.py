import os
import time
import uuid

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["SUPABASE_JWT_SECRET"] = "test-secret-at-least-32-bytes-long!!"
os.environ["EXTRACTOR"] = "heuristic"

import jwt
import pytest
from fastapi.testclient import TestClient

from app.db.base import Base
from app.db.session import engine
from app.main import app


@pytest.fixture(autouse=True)
def storage_dir(tmp_path, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "storage_dir", str(tmp_path / "storage"))


@pytest.fixture(autouse=True)
def db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def client():
    return TestClient(app)


def make_token(user_id: uuid.UUID | None = None, email="a@example.com", exp_offset=3600) -> str:
    claims = {"sub": str(user_id or uuid.uuid4()), "email": email, "aud": "authenticated",
              "exp": int(time.time()) + exp_offset}
    return jwt.encode(claims, os.environ["SUPABASE_JWT_SECRET"], algorithm="HS256")


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
