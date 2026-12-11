"""Backend client. Results are written to an outbox first, so a network drop while reporting never
causes the agent to redo an application; the outbox is flushed on the next loop."""
import json
import logging
from pathlib import Path
import time

import httpx

from ats_agent import __version__

log = logging.getLogger("ats_agent")


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status, self.detail = status, detail


class Api:
    def __init__(self, server: str, token: str, outbox: Path, client: httpx.Client | None = None):
        self.http = client or httpx.Client(base_url=server.rstrip("/"), timeout=30,
                                           headers={"X-Agent-Token": token, "User-Agent": f"ats-agent/{__version__}"})
        self.outbox = outbox

    def _call(self, method: str, path: str, **kw):
        r = self.http.request(method, path, **kw)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise ApiError(r.status_code, str(detail))
        return r

    def heartbeat(self) -> dict:
        return self._call("POST", "/api/agent/heartbeat", json={"agent_version": __version__}).json()

    def tasks(self) -> list[dict]:
        return self._call("GET", "/api/agent/tasks").json()

    def claim(self, task_id: str) -> dict:
        return self._call("POST", f"/api/agent/tasks/{task_id}/claim").json()

    def resume(self, task: dict, dest: Path) -> Path:
        dest.write_bytes(self._call("GET", task["resume"]["download_path"]).content)
        return dest

    def progress(self, task_id: str, stage: str) -> None:
        self._call("POST", f"/api/agent/tasks/{task_id}/progress", json={"stage": stage})

    def preflight(self, task_id: str) -> dict:
        return self._call("POST", f"/api/agent/tasks/{task_id}/preflight").json()

    # --- results go through the outbox
    def awaiting_user(self, task_id: str, kind: str, reason: str, fields: list[str] | None = None) -> None:
        self._report(f"/api/agent/tasks/{task_id}/awaiting-user", {"kind": kind, "reason": reason, "fields": fields or []})

    def complete(self, task_id: str, body: dict) -> None:
        self._report(f"/api/agent/tasks/{task_id}/complete", body)

    def fail(self, task_id: str, error: str, retryable: bool) -> None:
        self._report(f"/api/agent/tasks/{task_id}/fail", {"error": error, "retryable": retryable})

    def _load(self) -> list[dict]:
        return json.loads(self.outbox.read_text()) if self.outbox.exists() else []

    def _save(self, items: list[dict]) -> None:
        self.outbox.parent.mkdir(parents=True, exist_ok=True)
        self.outbox.write_text(json.dumps(items))

    def _report(self, path: str, body: dict) -> None:
        self._save(self._load() + [{"path": path, "body": body, "at": time.time()}])
        self.flush()

    def flush(self) -> int:
        """Send queued reports in order. Stops at the first network error; drops ones the server rejects (4xx)."""
        items, sent = self._load(), 0
        while items:
            item = items[0]
            try:
                self._call("POST", item["path"], json=item["body"])
            except ApiError as exc:
                if exc.status >= 500:
                    break
                log.warning("Server rejected report %s: %s", item["path"].split("/")[-1], exc.status)
            except httpx.HTTPError:
                break
            items.pop(0)
            sent += 1
            self._save(items)
        return sent

    @property
    def pending_reports(self) -> int:
        return len(self._load())
