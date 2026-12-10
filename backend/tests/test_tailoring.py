import hashlib
import io
import json
from pathlib import Path
import uuid

from docx import Document
from pypdf import PdfReader

from app.services.tailoring.engine import apply_rewrite, build_content
from app.services.tailoring.factcheck import unsupported
from tests.conftest import auth, make_token
from tests.samples import make_pdf
from tests.test_discovery import boards, gh_job, setup_user  # noqa: F401
from tests.test_matching import approve_profile

SNAP = json.loads((Path(__file__).parent / "data" / "match_cases.json").read_text())["candidates"]["fresher_backend"]
SNAP = SNAP | {"experience_summary": "Final-year CS student who builds data tools.",
               "contact_details": {"email": "f@example.com"}}
JD = "Requirements\n- Python, Postgres, SQL, REST APIs\n- Docker is a plus"


def all_text(content: dict) -> str:
    return json.dumps(content)


def test_reorders_and_uses_job_wording_without_adding_facts():
    t = build_content(SNAP, "Backend Intern", "Acme", JD)
    c = t.content
    assert c["skills"][:3] == ["Python", "Postgres", "REST APIs"]
    assert len(c["skills"]) == len(SNAP["skills"])
    assert {x["type"] for x in t.changes} >= {"renamed", "reordered"}
    # structured facts copied verbatim
    assert c["experience"][0]["company"] == "Acme Analytics" and c["experience"][0]["start_date"] == "Jun 2025"
    assert c["education"] == SNAP["education"]
    assert "Kubernetes" not in all_text(c)


def test_factcheck_flags_invented_content():
    facts = json.dumps(SNAP)
    allowed = {"Python", "FastAPI", "PostgreSQL", "SQL", "React", "Git", "Docker", "REST APIs"}
    assert unsupported("Built REST APIs with FastAPI and PostgreSQL", facts, allowed) == []
    probs = unsupported("Built Kubernetes services, cutting latency 40%; AWS certified", facts, allowed)
    assert any("Kubernetes" in p for p in probs) and any("40" in p for p in probs) and any("certified" in p for p in probs)


def test_ai_rewrite_accepted_only_when_grounded():
    t = build_content(SNAP, "Backend Intern", "Acme", JD)
    apply_rewrite(t, SNAP, {
        "summary": "Computer science student building data tools with Python and PostgreSQL.",
        "experience": [{"index": 0, "bullets": ["Led a team of 5 building Kafka pipelines"]}],
        "projects": [{"index": 0, "bullets": ["Full-stack job tracker using Next.js, FastAPI and PostgreSQL"]}],
    })
    assert t.content["summary"].startswith("Computer science student")
    assert t.content["experience"][0]["bullets"][0] != "Led a team of 5 building Kafka pipelines"
    assert any("Kept original experience[0]" in w for w in t.warnings)
    job_tracker = next(p for p in t.content["projects"] if p["source"] == "projects[0]")
    assert job_tracker["bullets"] == ["Full-stack job tracker using Next.js, FastAPI and PostgreSQL"]
    assert any(c["type"] == "reworded" and c["source"] == "summary" for c in t.changes)


def test_ollama_down_falls_back(monkeypatch):
    from app.core.config import get_settings
    from app.services.tailoring.engine import tailor
    monkeypatch.setattr(get_settings(), "tailor", "ollama")
    monkeypatch.setattr(get_settings(), "ollama_url", "http://127.0.0.1:9")
    t = tailor(SNAP, "Backend Intern", "Acme", JD)
    assert t.generator == "tailor-v1" and "not reworded" in t.warnings[0]


def _setup(client, boards):
    boards.gh["acme"] = [
        gh_job(10, "Backend Engineer Intern") | {"content": "Requirements\n- Python, Postgres, SQL, REST APIs, Git"},
        gh_job(12, "Senior Platform Engineer") | {"content": "Requirements\n- 8+ years with Go, Kafka, Kubernetes"},
    ]
    boards.lever["beta"] = []
    h = setup_user(client)
    pdf = make_pdf()
    up = client.post("/api/resumes/upload", headers=h, files={"file": ("cv.pdf", pdf, "application/pdf")}).json()
    approve_profile(client, h, SNAP)
    run = client.post("/api/jobs/discover", headers=h).json()
    return h, run, up, pdf


def test_auto_tailor_download_and_master_untouched(client, boards):
    h, run, up, pdf = _setup(client, boards)
    assert run["stats"]["resumes_generated"] == 1
    lst = client.get("/api/tailored-resumes", headers=h).json()
    assert len(lst) == 1 and lst[0]["company_name"] == "Acme"
    t = client.get(f"/api/tailored-resumes/{lst[0]['id']}", headers=h).json()
    assert t["source_resume_id"] == up["id"] and t["profile_version"] == 1 and t["match_id"]
    assert t["generated_content"]["target"]["job_title"] == "Backend Engineer Intern"

    d = client.get(f"/api/tailored-resumes/{t['id']}/download?format=docx", headers=h)
    text = "\n".join(p.text for p in Document(io.BytesIO(d.content)).paragraphs)
    assert "Acme Analytics" in text and "Postgres" in text
    p = client.get(f"/api/tailored-resumes/{t['id']}/download?format=pdf", headers=h)
    assert "Acme Analytics" in PdfReader(io.BytesIO(p.content)).pages[0].extract_text()

    master = client.get(f"/api/resumes/{up['id']}/download", headers=h).content
    assert hashlib.sha256(master).digest() == hashlib.sha256(pdf).digest()


def test_tailor_rules_and_new_versions(client, boards):
    h, _, _, _ = _setup(client, boards)
    skipped = client.get("/api/jobs?status=skipped", headers=h).json()["items"][0]
    assert client.post(f"/api/jobs/{skipped['id']}/tailor-resume", headers=h).status_code == 409
    eligible = client.get("/api/jobs?status=eligible,resume_generated", headers=h).json()["items"][0]
    r = client.post(f"/api/jobs/{eligible['id']}/tailor-resume", headers=h)
    assert r.status_code == 201
    assert len(client.get(f"/api/tailored-resumes?job_id={eligible['id']}", headers=h).json()) == 2

    rep = client.post(f"/api/tailored-resumes/{r.json()['id']}/report", headers=h,
                      json={"section": "skills", "note": "I don't know Docker well"}).json()
    assert rep["reports"][0]["note"] == "I don't know Docker well"


def test_tailored_isolated(client, boards):
    h, _, _, _ = _setup(client, boards)
    tid = client.get("/api/tailored-resumes", headers=h).json()[0]["id"]
    other = auth(make_token(uuid.uuid4()))
    for path in ("", "/download"):
        assert client.get(f"/api/tailored-resumes/{tid}{path}", headers=other).status_code == 404
    assert client.post(f"/api/tailored-resumes/{tid}/report", headers=other,
                       json={"section": "x", "note": "y"}).status_code == 404
