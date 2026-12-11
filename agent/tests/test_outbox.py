import httpx

from ats_agent.api import Api


def test_outbox_survives_network_failure(tmp_path):
    state = {"up": False, "got": []}

    def handler(req: httpx.Request):
        if not state["up"]:
            raise httpx.ConnectError("down")
        state["got"].append(req.url.path)
        return httpx.Response(200, json={"ok": True})

    api = Api("http://x", "t", tmp_path / "outbox.json",
              client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    api.complete("t1", {"idempotency_key": "k"})
    assert api.pending_reports == 1  # kept, not lost, and the agent won't redo the application
    state["up"] = True
    assert api.flush() == 1 and api.pending_reports == 0
    assert state["got"] == ["/api/agent/tasks/t1/complete"]


def test_rejected_report_is_dropped(tmp_path):
    api = Api("http://x", "t", tmp_path / "o.json", client=httpx.Client(
        base_url="http://x", transport=httpx.MockTransport(lambda r: httpx.Response(409, json={"detail": "Task is failed"}))))
    api.fail("t1", "x", False)
    assert api.pending_reports == 0
