"""Agent loop: heartbeat → fetch → claim → apply → report. One application at a time, in a visible browser."""
from dataclasses import dataclass
import logging
from pathlib import Path
import tempfile
import time

from ats_agent import forms
from ats_agent.api import Api, ApiError

log = logging.getLogger("ats_agent")


@dataclass
class Outcome:
    result: str  # submitted | awaiting_user | failed | released
    detail: str = ""


class Runner:
    def __init__(self, api: Api, context, watch_seconds: float = 1200, poll: float = 2.0):
        self.api, self.context, self.watch_seconds, self.poll = api, context, watch_seconds, poll

    # ---------------------------------------------------------------- helpers
    def _pause(self, task: dict, page, kind: str, reason: str, fields=None) -> Outcome:
        log.info("task %s paused: %s", task["task_id"][:8], kind)
        self.api.awaiting_user(task["task_id"], kind, reason, fields)
        try:
            page.bring_to_front()
        except Exception:
            pass
        return self._watch(task, page, after_pause=True)

    def _watch(self, task: dict, page, after_pause: bool) -> Outcome:
        """Wait for the confirmation page (you finish the step in this browser window)."""
        platform = task["job"]["source"]
        deadline = time.monotonic() + self.watch_seconds
        while time.monotonic() < deadline:
            if page.is_closed():
                return Outcome("awaiting_user", "Tab closed; mark the result on the dashboard")
            text = forms.confirmation(page, platform)
            if text:
                return self._complete(task, page, text, "user_in_agent_browser" if after_pause else "agent")
            page.wait_for_timeout(self.poll * 1000)
        return Outcome("awaiting_user", "Still waiting for you; tab left open")

    def _complete(self, task: dict, page, text: str, by: str) -> Outcome:
        self.api.complete(task["task_id"], {"idempotency_key": task["idempotency_key"], "confirmation_url": page.url,
                                            "confirmation_text": text[:1000], "submitted_by": by})
        log.info("task %s submitted (evidence seen)", task["task_id"][:8])
        return Outcome("submitted", text)

    # ---------------------------------------------------------------- one application
    def execute(self, task: dict) -> Outcome:
        tid, platform = task["task_id"], task["job"]["source"]
        if platform not in forms.PLATFORMS:
            self.api.fail(tid, f"No workflow for {platform}", retryable=False)
            return Outcome("failed", "unsupported platform")
        page = self.context.new_page()
        submitted_clicked = False
        try:
            resume = Path(tempfile.mkdtemp()) / task["resume"]["file_name"]
            self.api.resume(task, resume)
            page.goto(task["job"]["apply_url"], wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(1500)
            self.api.progress(tid, "opened")

            gate = forms.login_or_otp(page)
            if gate:
                return self._pause(task, page, gate, "Sign in or enter the code in the agent's browser window.")
            if forms.confirmation(page, platform):
                self.api.fail(tid, "Page already shows a submitted application", retryable=False)
                return Outcome("failed", "already submitted")

            form = page.locator(forms.PLATFORMS[platform]["form"]).first
            if not form.count() or not form.locator("input").count():
                return self._pause(task, page, "unexpected_page", "Couldn't find the application form on this page.")

            self.api.progress(tid, "filling")
            res = forms.fill_form(form, task["profile"], str(resume))
            self.api.progress(tid, "uploaded" if res.resume_uploaded else "filling")
            if not res.resume_uploaded:
                return self._pause(task, page, "missing_info", "Couldn't find the resume upload. Attach it yourself.",
                                   ["Resume"])
            if res.unanswered:
                return self._pause(task, page, "missing_info",
                                   "These questions need your answer (not in your verified profile): "
                                   + "; ".join(res.unanswered[:6]), res.unanswered)
            if forms.captcha_visible(page):
                return self._pause(task, page, "captcha", "Solve the CAPTCHA in the agent's browser, then submit.")

            pre = self.api.preflight(tid)
            if not pre["ok"]:
                if pre.get("released"):
                    page.close()
                    return Outcome("released", "; ".join(pre["problems"]))
                self.api.fail(tid, "; ".join(pre["problems"]), retryable=False)
                return Outcome("failed", "; ".join(pre["problems"]))

            if pre["submit_mode"] != "auto":
                return self._pause(task, page, "review_before_submit",
                                   "Form filled. Check it in the agent's browser and click Submit yourself.")

            submitted_clicked = True
            form.locator(forms.PLATFORMS[platform]["submit"]).last.click()
            page.wait_for_load_state("domcontentloaded", timeout=30000)
            for _ in range(10):
                text = forms.confirmation(page, platform)
                if text:
                    return self._complete(task, page, text, "agent")
                page.wait_for_timeout(1000)
            if forms.captcha_visible(page):
                return self._pause(task, page, "captcha", "A CAPTCHA appeared after Submit. Solve it in the agent's browser.")
            errs = forms.validation_errors(form) if form.count() else []
            if errs:
                return self._pause(task, page, "missing_info", "The form reported errors: " + "; ".join(errs), errs)
            return self._pause(task, page, "unexpected_page",
                               "Clicked Submit but saw no confirmation. Check the browser; it may still need you.")
        except ApiError as exc:
            log.warning("task %s api error %s", tid[:8], exc.status)
            return Outcome("failed", str(exc))
        except Exception as exc:
            log.warning("task %s error: %s", tid[:8], type(exc).__name__)
            if submitted_clicked:  # might have gone through: never retry, ask the user
                self.api.awaiting_user(tid, "unexpected_page", f"Error after clicking Submit ({type(exc).__name__}). "
                                       "Check whether the application went through.")
                return Outcome("awaiting_user", type(exc).__name__)
            self.api.fail(tid, f"{type(exc).__name__}: {str(exc)[:300]}", retryable=True)
            try:
                page.close()
            except Exception:
                pass
            return Outcome("failed", type(exc).__name__)

    # ---------------------------------------------------------------- loop
    def run_once(self, pause_file: Path | None = None) -> list[Outcome]:
        self.api.flush()
        if pause_file and pause_file.exists():
            log.info("paused locally (%s exists)", pause_file)
            return []
        hb = self.api.heartbeat()
        if not hb["automation_enabled"]:
            return []
        out = []
        for t in self.api.tasks():
            try:
                task = self.api.claim(t["id"])
            except ApiError as exc:
                if "Daily limit" in exc.detail or "paused" in exc.detail:
                    break
                continue
            out.append(self.execute(task))
            if pause_file and pause_file.exists():
                break
        return out
