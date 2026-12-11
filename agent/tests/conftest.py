import functools
import http.server
import os
from pathlib import Path
import shutil
import threading

import pytest
from playwright.sync_api import sync_playwright

FIXTURES = Path(__file__).parent / "fixtures"


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        name = path.split("?")[0].rstrip("/").split("/")[-1]  # /greenhouse/x.html -> fixtures/x.html
        return str(FIXTURES / name)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def site():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def _chrome() -> str | None:
    return os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")


@pytest.fixture
def context(tmp_path):
    with sync_playwright() as pw:
        exe = _chrome()
        browser = pw.chromium.launch(headless=True, **({"executable_path": exe} if exe else {}))
        ctx = browser.new_context()
        yield ctx
        browser.close()


class FakeApi:
    """Stands in for the backend. Records every call."""

    def __init__(self, submit_mode="auto", preflight=None):
        self.calls: list[tuple] = []
        self.submit_mode = submit_mode
        self._preflight = preflight or {"ok": True, "problems": [], "released": False}
        self.on_pause = None

    def resume(self, task, dest):
        dest.write_bytes(b"%PDF-1.4 fake resume")
        return dest

    def progress(self, tid, stage):
        self.calls.append(("progress", stage))

    def preflight(self, tid):
        self.calls.append(("preflight",))
        return {**self._preflight, "submit_mode": self.submit_mode}

    def awaiting_user(self, tid, kind, reason, fields=None):
        self.calls.append(("awaiting_user", kind, reason, fields))
        if self.on_pause:
            self.on_pause()

    def complete(self, tid, body):
        self.calls.append(("complete", body))

    def fail(self, tid, error, retryable):
        self.calls.append(("fail", error, retryable))

    def kinds(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def make_task(site):
    def _make(platform: str, page: str, **profile):
        base = {"first_name": "Priya", "last_name": "Sharma", "full_name": "Priya Sharma",
                "email": "priya@example.com", "phone": "+91 98765 43210", "linkedin": "https://linkedin.com/in/p",
                "github": "https://github.com/p", "current_company": None, "location": "Pune",
                "work_authorization": {"country": "India", "authorized": True, "requires_sponsorship": False}}
        return {"task_id": "11111111-2222-3333-4444-555555555555", "idempotency_key": "k1",
                "job": {"source": platform, "apply_url": f"{site}/{platform}/{page}", "title": "X", "company": "Acme"},
                "profile": {**base, **profile}, "resume": {"download_path": "/r", "file_name": "Priya_Resume.pdf"}}
    return _make
