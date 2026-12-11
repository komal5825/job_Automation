# ATS desktop agent

Runs on your computer and works through applications you (or auto-queue) put in the queue. It uses a visible
browser with its own profile, so you sign in to job sites yourself; it never sees or stores portal passwords.

## Setup
```bash
cd agent
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
playwright install chromium        # or use your installed Chrome (default channel)
```
In the web app: **Settings → Desktop agent → Pair an agent**, copy the token (shown once), then:
```bash
python -m ats_agent login --server http://localhost:8000 --token ats_agent_...
python -m ats_agent status
python -m ats_agent run            # Ctrl+C to stop
```
Pause without stopping: `python -m ats_agent pause` / `resume`, or turn automation off in Settings.

## What it does per application
1. Claims the task (10-minute lease), downloads the tailored resume, opens the apply page.
2. Stops and asks you if it sees a sign-in page, OTP, CAPTCHA, or no application form.
3. Fills only verified profile facts: name, email, phone, links, current company, location, and yes/no work
   authorization / sponsorship questions when your profile states them. Uploads the tailored resume.
4. Any required question it can't answer from your profile (free-text questions, consent boxes, unknown
   dropdowns) → pauses with the list of questions. You answer them in the agent's browser window.
5. Right before submitting, asks the server to recheck: automation on, daily limit, job still open, not already
   applied to this role.
6. **Review mode (default):** leaves the filled form for you to check and click Submit.
   **Auto mode** (Settings): clicks Submit itself.
7. Marks the application **submitted only when it sees the confirmation page** ("Thank you for applying" etc.),
   and sends that as evidence. A click alone is never treated as success.

While paused it watches the tab for up to `watch_minutes` (default 20) and records the submission if you finish
it there. After that the tab stays open; mark the outcome on the Applications page.

## Safety
- Results are written to `~/.ats-agent/outbox.json` before sending, so a network drop never makes it redo an
  application. If it loses contact *while submitting*, the server asks you to check instead of retrying.
- Logs (`~/.ats-agent/logs/agent.log`) contain task ids and stages only, no personal data.
- The token is kept in your OS credential store when available (`keyring`), else `~/.ats-agent/token` (mode 600).

## Supported sites
Greenhouse and Lever hosted application pages. The form logic was tested against local copies of those page
layouts, not the live sites; expect the first real runs to need your help more often.

Tests: `pytest` (needs Chrome or `playwright install chromium`).
