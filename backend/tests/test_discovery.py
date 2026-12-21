from datetime import datetime, timedelta, timezone
import json
import uuid

import httpx
import pytest

from app.services.discovery import links, sources as src
from app.services.discovery.normalize import canonical_url, dedupe_key, html_to_text
from app.services.discovery.scheduler import due_slots
from tests.conftest import auth, make_token

NOW = datetime.now(timezone.utc)


def gh_job(id_, title, loc="Bengaluru, India", days_old=1):
    return {"id": id_, "title": title, "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{id_}?gh_src=x",
            "location": {"name": loc}, "updated_at": (NOW - timedelta(days=days_old)).isoformat(),
            "content": "&lt;p&gt;Build things with &lt;b&gt;Python&lt;/b&gt;&lt;/p&gt;&lt;ul&gt;&lt;li&gt;SQL&lt;/li&gt;&lt;/ul&gt;",
            "departments": [{"id": 1, "name": "Engineering"}], "offices": []}


def lever_post(id_, title, loc="Bengaluru", mode="hybrid", commitment="Full-time"):
    return {"id": id_, "text": title, "hostedUrl": f"https://jobs.lever.co/beta/{id_}",
            "applyUrl": f"https://jobs.lever.co/beta/{id_}/apply",
            "categories": {"location": loc, "commitment": commitment, "team": "Data"},
            "workplaceType": mode, "createdAt": int((NOW - timedelta(days=2)).timestamp() * 1000),
            "descriptionPlain": "We need a data engineer.", "lists": [{"text": "Requirements", "content": "<li>Python</li>"}],
            "additionalPlain": ""}


class FakeBoards:
    """Mock Greenhouse + Lever. Mutate .gh / .lever between runs to simulate changes."""

    def __init__(self):
        self.gh = {"acme": [gh_job(1, "Backend Engineer"), gh_job(2, "Sales Manager"),
                            gh_job(3, "Data Engineer", loc="Remote"), gh_job(4, "Python Developer", days_old=90)]}
        self.lever = {"beta": [lever_post("a1", "Data Engineer", loc="Remote", mode="remote"),
                               lever_post("a2", "Backend Engineer Intern", commitment="Internship")]}
        self.calls = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        parts = request.url.path.strip("/").split("/")
        if request.url.host == "boards-api.greenhouse.io":
            board = parts[2]
            if board not in self.gh:
                return httpx.Response(404, json={"status": 404, "error": "Job not found"})
            return httpx.Response(200, json={"jobs": self.gh[board], "meta": {"total": len(self.gh[board])}})
        if request.url.host == "api.lever.co":
            board = parts[2]
            if board not in self.lever:
                return httpx.Response(404, json={"ok": False})
            skip, limit = int(request.url.params["skip"]), int(request.url.params["limit"])
            return httpx.Response(200, json=self.lever[board][skip:skip + limit])
        return httpx.Response(500)


@pytest.fixture
def boards(monkeypatch):
    fb = FakeBoards()
    monkeypatch.setattr(src, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(fb.handler)))
    return fb


def setup_user(client, prefs=None):
    h = auth(make_token(uuid.uuid4()))
    assert client.post("/api/sources", headers=h, json={"provider": "greenhouse", "board_token": "acme",
                                                        "company_name": "Acme"}).status_code == 201
    assert client.post("/api/sources", headers=h, json={"provider": "lever", "board_token": "beta",
                                                        "company_name": "Beta"}).status_code == 201
    if prefs is not None:
        assert client.put("/api/preferences", headers=h, json=prefs).status_code == 200
    return h


def test_helpers():
    assert html_to_text("&lt;p&gt;Hi&lt;/p&gt;&lt;ul&gt;&lt;li&gt;A&lt;/li&gt;&lt;/ul&gt;") == "Hi\n- A"
    assert canonical_url("HTTPS://Jobs.Lever.co/x/1/?utm_source=li#top") == "https://jobs.lever.co/x/1"
    assert dedupe_key("Acme Pvt Ltd", "Data Engineer", "Remote") == dedupe_key("ACME", "data engineer", "remote")


def test_add_source_validates_board(client, boards):
    h = auth(make_token())
    r = client.post("/api/sources", headers=h, json={"provider": "greenhouse", "board_token": "nope"})
    assert r.status_code == 400 and "not found" in r.json()["detail"]
    r = client.post("/api/sources", headers=h, json={"provider": "greenhouse", "board_token": "acme"})
    assert r.status_code == 201 and r.json()["open_jobs"] == 4 and r.json()["company_name"] == "Acme"
    assert client.post("/api/sources", headers=h, json={"provider": "greenhouse", "board_token": "ACME"}).status_code == 409
    bad = client.post("/api/sources", headers=h, json={"provider": "greenhouse", "board_token": "../x"})
    assert bad.status_code == 422


@pytest.fixture
def public_dns(monkeypatch):
    ips = {"internal.example": "10.0.0.5"}
    monkeypatch.setattr(links.socket, "getaddrinfo",
                        lambda host, port: [(0, 0, 0, "", (ips.get(host, "93.184.216.34"), 0))])


@pytest.mark.parametrize("link,expected", [
    ("https://boards.greenhouse.io/Acme/jobs/1", ("greenhouse", "acme", "us")),
    ("https://job-boards.greenhouse.io/acme", ("greenhouse", "acme", "us")),
    ("https://boards.greenhouse.io/embed/job_board?for=acme", ("greenhouse", "acme", "us")),
    ("jobs.lever.co/beta/a1", ("lever", "beta", "us")),
    ("https://jobs.eu.lever.co/beta", ("lever", "beta", "eu")),
])
def test_direct_board_links_need_no_download(link, expected):
    assert links.resolve(None, link) == expected


def test_add_source_from_careers_page(client, monkeypatch, public_dns):
    fb = FakeBoards()

    def handler(request):
        if request.url.host == "acme.example":
            if request.url.path == "/jobs":
                return httpx.Response(301, headers={"location": "/careers"})
            return httpx.Response(200, text='<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme">')
        if request.url.host == "other.example":
            return httpx.Response(200, text="<h1>Careers</h1>")
        if request.url.host == "sneaky.example":
            return httpx.Response(302, headers={"location": "http://internal.example/"})
        assert request.url.host != "internal.example"
        return fb.handler(request)

    monkeypatch.setattr(src, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    h = auth(make_token())
    add = lambda link: client.post("/api/sources", headers=h, json={"provider": "lever", "board_token": link})
    r = add("https://acme.example/jobs")
    assert r.status_code == 201, r.text
    assert r.json()["provider"] == "greenhouse" and r.json()["board_token"] == "acme"
    r = add("https://other.example/careers")
    assert r.status_code == 201 and r.json()["provider"] == "website" and r.json()["open_jobs"] == 0
    assert "don't allow" in add("https://www.linkedin.com/jobs/").json()["detail"]
    for bad in ("https://internal.example/", "https://sneaky.example/", "https://acme.example:8000/"):
        r = add(bad)
        assert r.status_code == 400 and "allowed" in r.json()["detail"], bad


def test_website_jobs_are_read_from_job_data(client, monkeypatch, public_dns):
    posting = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Data Engineer",
               "description": "<p>Python</p>", "datePosted": NOW.date().isoformat(),
               "jobLocation": {"@type": "Place", "address": {"addressLocality": "Pune"}}}

    def handler(request):
        if request.url.path == "/careers":
            return httpx.Response(200, text='<a href="/careers/data-engineer">Data Engineer</a>')
        return httpx.Response(200, text=f'<script type="application/ld+json">{json.dumps(posting)}</script>')

    monkeypatch.setattr(src, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    h = auth(make_token())
    r = client.post("/api/sources", headers=h, json={"provider": "greenhouse",
                                                     "board_token": "https://www.acme.example/careers"})
    assert r.status_code == 201, r.text
    assert r.json()["company_name"] == "Acme" and r.json()["open_jobs"] == 1
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["status"] == "succeeded" and run["stats"]["new_jobs"] == 1
    job = client.get("/api/jobs", headers=h).json()["items"][0]
    assert job["job_title"] == "Data Engineer" and job["location"] == "Pune"
    assert job["job_url"] == "https://www.acme.example/careers/data-engineer"


def test_discovery_normalizes_filters_and_dedupes(client, boards):
    h = setup_user(client, {"preferred_titles": ["Engineer", "Python Developer"], "locations": ["Bengaluru"],
                            "work_modes": ["remote", "hybrid"], "excluded_companies": [], "max_age_days": 30})
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["status"] == "succeeded", run
    s = run["stats"]
    assert s["fetched"] == 6 and s["new_jobs"] == 6
    # Remote Data Engineer exists at Acme (greenhouse) and Beta (lever): different companies -> not duplicates
    assert s["duplicates"] == 0

    page = client.get("/api/jobs", headers=h).json()
    by_title = {(j["company_name"], j["job_title"]): j for j in page["items"]}
    assert by_title[("Acme", "Backend Engineer")]["status"] == "discovered"
    assert by_title[("Acme", "Sales Manager")]["status"] == "filtered"
    assert by_title[("Acme", "Data Engineer")]["status"] == "discovered", "remote passes the location filter"
    old = by_title[("Acme", "Python Developer")]
    assert old["status"] == "filtered" and "30 days" in old["filter_reasons"][0]
    assert by_title[("Beta", "Data Engineer")]["work_mode"] == "remote"
    assert page["counts"] == {"discovered": 4, "filtered": 2}

    detail = client.get(f"/api/jobs/{by_title[('Acme', 'Backend Engineer')]['id']}", headers=h).json()
    assert detail["job_description"] == "Build things with Python\n- SQL"
    assert detail["job_url"] == "https://boards.greenhouse.io/acme/jobs/1"
    lever = client.get(f"/api/jobs/{by_title[('Beta', 'Data Engineer')]['id']}", headers=h).json()
    assert "Requirements\n- Python" in lever["job_description"]


def test_cross_source_duplicate(client, boards):
    boards.lever["beta"].append(lever_post("a3", "Backend Engineer", loc="Bengaluru, India"))
    h = auth(make_token())
    client.post("/api/sources", headers=h, json={"provider": "greenhouse", "board_token": "acme", "company_name": "Acme"})
    client.post("/api/sources", headers=h, json={"provider": "lever", "board_token": "beta", "company_name": "Acme"})
    run = client.post("/api/jobs/discover", headers=h).json()
    # Backend Engineer/Bengaluru and Data Engineer/Remote appear on both boards for the same company
    assert run["stats"]["duplicates"] == 2
    dups = client.get("/api/jobs?status=duplicate", headers=h).json()["items"]
    assert {d["job_title"] for d in dups} == {"Backend Engineer", "Data Engineer"}
    assert all(d["source"] == "lever" and d["duplicate_of_job_id"] for d in dups)


def test_rerun_is_idempotent_and_closes_removed_jobs(client, boards):
    h = setup_user(client)
    client.post("/api/jobs/discover", headers=h)
    boards.gh["acme"] = boards.gh["acme"][1:]  # job 1 taken down
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["stats"]["new_jobs"] == 0 and run["stats"]["new_matches"] == 0
    assert run["stats"]["closed"] == 1
    titles = [j["job_title"] for j in client.get("/api/jobs", headers=h).json()["items"]]
    assert "Backend Engineer" not in titles
    closed = client.get("/api/jobs?active_only=false&q=backend", headers=h).json()["items"]
    assert any(not j["is_active"] for j in closed)


def test_source_error_is_partial_not_fatal(client, boards):
    h = setup_user(client)
    del boards.lever["beta"]
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["status"] == "partial"
    assert run["errors"][0]["source"] == "lever:beta"
    assert run["stats"]["fetched"] == 4
    srcs = {s["board_token"]: s for s in client.get("/api/sources", headers=h).json()}
    assert srcs["beta"]["last_error"] and srcs["acme"]["last_error"] is None


def test_lever_pagination(client, boards, monkeypatch):
    monkeypatch.setattr(src.Lever, "PAGE", 1)
    h = setup_user(client)
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["stats"]["fetched"] == 6
    assert sum("api.lever.co" in c for c in boards.calls) >= 3


def test_jobs_isolated_between_users(client, boards):
    a = setup_user(client)
    client.post("/api/jobs/discover", headers=a)
    job_id = client.get("/api/jobs", headers=a).json()["items"][0]["id"]
    b = auth(make_token(uuid.uuid4()))
    assert client.get("/api/jobs", headers=b).json()["total"] == 0
    assert client.get(f"/api/jobs/{job_id}", headers=b).status_code == 404


def test_preferences_validation_and_defaults(client):
    h = auth(make_token())
    p = client.get("/api/preferences", headers=h).json()
    assert p["discovery_times"] == ["09:00", "13:00", "18:00"] and p["timezone"] == "Asia/Kolkata"
    assert client.put("/api/preferences", headers=h, json={"discovery_times": ["25:00"]}).status_code == 422
    assert client.put("/api/preferences", headers=h, json={"timezone": "Mars/Base"}).status_code == 422
    p = client.put("/api/preferences", headers=h, json={"discovery_times": ["18:00", "08:30"], "timezone": "Europe/London"}).json()
    assert p["discovery_times"] == ["08:30", "18:00"] and p["timezone"] == "Europe/London"


def test_due_slots_use_user_timezone():
    # 03:35 UTC = 09:05 IST
    now = datetime(2026, 12, 9, 3, 35, tzinfo=timezone.utc)
    assert due_slots(["09:00", "13:00"], "Asia/Kolkata", now) == ["2026-12-09 09:00"]
    assert due_slots(["09:00"], "Europe/London", now) == []
    assert due_slots(["09:00"], "Asia/Kolkata", now + timedelta(minutes=40)) == []  # beyond catch-up window


def test_scheduler_tick_runs_each_slot_once(client, boards, monkeypatch):
    from app.services.discovery import scheduler
    h = setup_user(client, {"discovery_times": ["09:00"]})
    now = datetime(2026, 12, 9, 3, 35, tzinfo=timezone.utc)
    assert scheduler.tick(now) == 1
    assert scheduler.tick(now + timedelta(minutes=1)) == 0
    runs = client.get("/api/discovery/runs", headers=h).json()
    assert [r["slot"] for r in runs] == ["2026-12-09 09:00"] and runs[0]["trigger"] == "schedule"


def test_job_board_search(client, monkeypatch):
    from app.core.config import get_settings
    calls = []

    def handler(request):
        calls.append((json.loads(request.content), request.headers["authorization"], dict(request.url.params)))
        row = {"status": "success", "source_id": "naukri", "title": "Data Engineer", "company_name": "Acme",
               "platform_url": "https://www.naukri.com/view?id=1", "location": {"raw": "Pune"}, "job_type": "fulltime",
               "published_date": NOW.date().isoformat()}
        return httpx.Response(201, json=[row, {**row, "platform_url": "https://www.naukri.com/view?id=2",
                                               "title": "Senior Data Engineer"},
                                         {**row, "platform_url": "javascript:alert(1)"}, {"status": "not_found"}])

    monkeypatch.setattr(src, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    h = auth(make_token())
    add = lambda board: client.post("/api/sources", headers=h, json={"provider": "apify", "board_token": board})
    assert "APIFY_TOKEN" in add("Naukri.com").json()["detail"]
    monkeypatch.setattr(get_settings(), "apify_token", "t0ken")
    assert add("Monster").status_code == 400
    assert add("Naukri.com").status_code == 201
    assert add("Naukri.com").status_code == 409
    assert not calls  # adding costs nothing

    run = client.post("/api/jobs/discover", headers=h).json()  # no titles yet: no spend, day not used up
    assert not calls and "job titles" in run["errors"][0]["error"]

    client.put("/api/preferences", headers=h, json={"preferred_titles": ["Data Engineer"], "locations": ["Pune"]})
    run = client.post("/api/jobs/discover", headers=h).json()
    assert run["status"] == "succeeded" and run["stats"]["new_jobs"] == 2, run
    body, authz, params = calls[0]
    assert body == {"keyword": "Data Engineer", "country": "India", "platforms": ["Naukri.com"],
                    "max_results": 20, "location": "Pune"}
    assert authz == "Bearer t0ken" and params == {"maxTotalChargeUsd": "0.12"}
    client.post("/api/jobs/discover", headers=h)
    assert len(calls) == 1  # once a day
    assert client.get("/api/sources", headers=h).json()[0]["open_jobs"] == 2

    from sqlalchemy import select
    from app.db.session import SessionLocal
    from app.models import Job, User
    from app.services.applications.service import Conflict, queue
    with SessionLocal() as db:  # portal jobs are never handed to the agent
        with pytest.raises(Conflict, match="yourself"):
            queue(db, db.scalar(select(User)), db.scalar(select(Job.id)))
