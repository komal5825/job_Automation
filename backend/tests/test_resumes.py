import uuid

import pytest

from app.schemas.resume import ProfileDraft
from app.services.ai.extractor import HeuristicExtractor, ground
from tests.conftest import auth, make_token
from tests.samples import RESUME_LINES, make_docx, make_pdf

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def upload(client, h, data, name, ctype):
    return client.post("/api/resumes/upload", headers=h, files={"file": (name, data, ctype)})


@pytest.mark.parametrize("maker,name,ctype", [(make_pdf, "cv.pdf", PDF), (make_docx, "cv.docx", DOCX)])
def test_upload_extracts_text(client, maker, name, ctype):
    h = auth(make_token())
    r = upload(client, h, maker(), name, ctype)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["is_master"] and body["has_text"]
    text = client.get(f"/api/resumes/{body['id']}/text", headers=h).json()["text"]
    assert "priya.sharma@example.com" in text and "FastAPI" in text


def test_rejects_wrong_type_and_spoofed_extension(client):
    h = auth(make_token())
    assert upload(client, h, b"hello", "cv.txt", "text/plain").status_code == 415
    assert upload(client, h, b"not really a pdf", "cv.pdf", PDF).status_code == 415


def test_rejects_too_large(client, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    assert upload(client, auth(make_token()), make_pdf(), "cv.pdf", PDF).status_code == 413


def test_single_master_and_download(client):
    h = auth(make_token())
    first = upload(client, h, make_pdf(), "a.pdf", PDF).json()
    second = upload(client, h, make_docx(), "b.docx", DOCX).json()
    listed = {r["id"]: r["is_master"] for r in client.get("/api/resumes", headers=h).json()}
    assert listed == {first["id"]: False, second["id"]: True}
    dl = client.get(f"/api/resumes/{first['id']}/download", headers=h)
    assert dl.status_code == 200 and dl.content.startswith(b"%PDF-")


def test_other_users_cannot_access(client):
    a, b = auth(make_token(uuid.uuid4())), auth(make_token(uuid.uuid4()))
    rid = upload(client, a, make_pdf(), "cv.pdf", PDF).json()["id"]
    for path in ("", "/text", "/download"):
        assert client.get(f"/api/resumes/{rid}{path}", headers=b).status_code == 404
    assert client.post(f"/api/resumes/{rid}/parse", headers=b).status_code == 404
    assert client.delete(f"/api/resumes/{rid}", headers=b).status_code == 404


def test_heuristic_extraction():
    ex = HeuristicExtractor().extract("\n".join(RESUME_LINES))
    d = ex.draft
    assert d.full_name == "Priya Sharma"
    assert d.contact_details.email == "priya.sharma@example.com"
    assert d.contact_details.phone and d.contact_details.phone.replace(" ", "").endswith("9876543210")
    assert {"Python", "SQL", "FastAPI", "React"} <= set(d.skills)
    assert d.education[0].institution == "ABC Institute of Technology"
    assert d.education[0].end_date == "2026"
    assert d.experience[0].title == "Software Intern" and d.experience[0].company == "Acme Analytics"
    assert d.experience[0].is_internship
    assert d.projects[0].name == "Job Tracker"
    assert d.certifications[0].name == "AWS Certified Cloud Practitioner"
    assert {l.label for l in d.links} == {"LinkedIn", "GitHub"}
    assert ex.confidence["location"] == "missing", "location is never guessed"


def test_grounding_drops_invented_items():
    text = "\n".join(RESUME_LINES)
    draft = ProfileDraft(full_name="Priya Sharma", skills=["Python", "Kubernetes"],
                         certifications=[{"name": "AWS Certified Cloud Practitioner"}, {"name": "PMP"}])
    grounded, warnings = ground(draft, text)
    assert grounded.skills == ["Python"]
    assert [c.name for c in grounded.certifications] == ["AWS Certified Cloud Practitioner"]
    assert len(warnings) == 2


def test_parse_then_review_saves_with_sources(client):
    h = auth(make_token())
    rid = upload(client, h, make_pdf(), "cv.pdf", PDF).json()["id"]
    ext = client.post(f"/api/resumes/{rid}/parse", headers=h).json()
    assert ext["extractor"] == "heuristic-v1"
    draft = ext["draft"]
    draft["location"] = "Pune"
    r = client.put("/api/profile/review", headers=h,
                   json={"resume_id": rid, "draft": draft, "edited_fields": ["location"]})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["is_approved"] and p["location"] == "Pune"
    assert p["field_sources"]["location"] == "manual"
    assert p["field_sources"]["skills"] == "resume"
    assert client.get("/api/profile", headers=h).json()["full_name"] == "Priya Sharma"


def test_review_rejects_unknown_field_and_foreign_resume(client):
    a, b = auth(make_token(uuid.uuid4())), auth(make_token(uuid.uuid4()))
    rid = upload(client, a, make_pdf(), "cv.pdf", PDF).json()["id"]
    assert client.put("/api/profile/review", headers=a,
                      json={"resume_id": rid, "draft": {}, "edited_fields": ["salary"]}).status_code == 422
    assert client.put("/api/profile/review", headers=b,
                      json={"resume_id": rid, "draft": {}}).status_code == 404


def test_ollama_failure_falls_back(client, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "extractor", "ollama")
    monkeypatch.setattr(get_settings(), "ollama_url", "http://127.0.0.1:9")
    h = auth(make_token())
    rid = upload(client, h, make_pdf(), "cv.pdf", PDF).json()["id"]
    ext = client.post(f"/api/resumes/{rid}/parse", headers=h).json()
    assert ext["extractor"] == "heuristic-v1"
    assert "unavailable" in ext["warnings"][0]
