from ats_agent.runner import Runner


def run(context, api, task, watch=1.0):
    return Runner(api, context, watch_seconds=watch, poll=0.2).execute(task)


def test_greenhouse_auto_submit_with_evidence(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi(submit_mode="auto")
    out = run(context, api, make_task("greenhouse", "gh_simple.html"))
    assert out.result == "submitted", api.calls
    page = context.pages[-1]
    assert "/confirmation" in page.url
    body = api.calls[-1][1]
    assert body["confirmation_text"].lower().startswith("thank you for applying")
    assert body["submitted_by"] == "agent" and body["idempotency_key"] == "k1"
    assert ("preflight",) in api.calls
    assert [c[1] for c in api.calls if c[0] == "progress"] == ["opened", "filling", "uploaded"]


def test_review_mode_pauses_and_detects_user_submit(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi(submit_mode="review")
    # Simulate the user clicking Submit in the agent's browser after the pause.
    api.on_pause = lambda: context.pages[-1].locator("button[type=submit]").click()
    out = run(context, api, make_task("greenhouse", "gh_simple.html"), watch=5)
    assert out.result == "submitted"
    pause = next(c for c in api.calls if c[0] == "awaiting_user")
    assert pause[1] == "review_before_submit"
    assert api.calls[-1][1]["submitted_by"] == "user_in_agent_browser"


def test_fills_only_verified_fields(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi(submit_mode="review")
    run(context, api, make_task("greenhouse", "gh_simple.html"))
    page = context.pages[-1]
    assert page.input_value("#first_name") == "Priya" and page.input_value("#email") == "priya@example.com"
    assert page.input_value("#q1") == "https://linkedin.com/in/p"
    assert page.input_value("#q2") == "Yes"
    assert page.locator("#resume").evaluate("e => e.files[0].name") == "Priya_Resume.pdf"


def test_unknown_questions_and_consent_pause(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi()
    out = run(context, api, make_task("greenhouse", "gh_custom.html"))
    assert out.result == "awaiting_user"
    pause = next(c for c in api.calls if c[0] == "awaiting_user")
    assert pause[1] == "missing_info"
    fields = pause[3]
    assert "Why do you want to work at Acme?" in fields
    assert "I agree to the privacy policy" in fields, "consent is never ticked for the user"
    assert "Will you now or in the future require sponsorship?" not in fields, "answered from verified profile"
    assert "preflight" not in api.kinds() and "complete" not in api.kinds()
    assert not context.pages[-1].locator("#ok").is_checked()


def test_unknown_work_auth_is_not_guessed(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi()
    run(context, api, make_task("greenhouse", "gh_simple.html", work_authorization={}))
    pause = next(c for c in api.calls if c[0] == "awaiting_user")
    assert any("authorized to work" in f for f in pause[3])
    assert context.pages[-1].input_value("#q2") == ""


def test_lever_form_and_captcha(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi(submit_mode="auto")
    assert run(context, api, make_task("lever", "lever_form.html")).result == "submitted"
    assert "/thanks" in api.calls[-1][1]["confirmation_url"]

    api2 = FakeApi(submit_mode="auto")
    out = run(context, api2, make_task("lever", "lever_captcha.html"))
    assert out.result == "awaiting_user"
    assert next(c for c in api2.calls if c[0] == "awaiting_user")[1] == "captcha"
    assert "complete" not in api2.kinds()
    page = context.pages[-1]
    assert page.input_value("input[name=name]") == "Priya Sharma"
    assert page.input_value("input[name='urls[GitHub]']") == "https://github.com/p"


def test_login_page_pauses(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi()
    out = run(context, api, make_task("greenhouse", "login.html"))
    assert out.result == "awaiting_user" and api.calls[-1][1] == "login_required"


def test_preflight_refusal(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi(preflight={"ok": False, "problems": ["Already submitted for this role"], "released": False})
    out = run(context, api, make_task("greenhouse", "gh_simple.html"))
    assert out.result == "failed" and api.calls[-1][0] == "fail" and api.calls[-1][2] is False
    released = FakeApi(preflight={"ok": False, "problems": ["Daily limit of 30 reached"], "released": True})
    assert run(context, released, make_task("greenhouse", "gh_simple.html")).result == "released"
    assert "fail" not in released.kinds()


def test_network_error_opening_page_is_retryable(context, make_task):
    from tests.conftest import FakeApi
    api = FakeApi()
    task = make_task("greenhouse", "gh_simple.html")
    task["job"]["apply_url"] = "http://127.0.0.1:1/nothing"
    out = run(context, api, task)
    assert out.result == "failed" and api.calls[-1][0] == "fail" and api.calls[-1][2] is True
