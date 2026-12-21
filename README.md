# ATS System

AI-assisted job discovery and application tracking. Done so far: Phase 1 (scaffold, auth, candidate profile), Phase 2 (resume upload, extraction, review), Phase 3 (job discovery from Greenhouse + Lever), Phase 4 (matching engine), Phase 5 (resume tailoring), Phase 6 (applications + desktop agent), Phase 7 (dashboard), Phase 8 (manual outcome tracking), Phase 9 (data export/delete, hardening).
See [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md) for phases 1-9 and open decisions.

```
backend/    FastAPI + SQLAlchemy 2 + Alembic (modular monolith)
agent/      Desktop agent: Python + Playwright, runs on your computer (see agent/README.md)
frontend/   Next.js 16 + React 19 + Tailwind 4 + Supabase Auth
supabase/   Supabase CLI migrations (schema + RLS)
```

## How auth works
Supabase Auth handles sign-up/sign-in in the browser. The backend never sees passwords; it verifies the
Supabase access token (JWKS, or the legacy HS256 secret) and creates a `users` row on first request.
So the PRD's `POST /api/auth/register|login` are replaced by Supabase, and `GET /api/auth/me` returns the current user.

## Run locally
1. Database (Supabase project `uifipcjsmrtylwhrkyao`):
   ```bash
   supabase login
   supabase init               # say No to the VS Code/Deno prompts; keeps existing migrations
   supabase link --project-ref uifipcjsmrtylwhrkyao
   supabase db push            # creates tables + RLS, marks Alembic at 0001
   ```
   Later schema changes: write an Alembic revision, then `alembic upgrade head --sql` into a new file in `supabase/migrations/`, or run `alembic upgrade head` directly.
2. Backend:
   ```bash
   cd backend
   python3 -m venv .venv && . .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env        # fill DB password in DATABASE_URL
   uvicorn app.main:app --reload   # http://localhost:8000/docs
   ```
3. Frontend:
   ```bash
   cd frontend
   npm install
   cp .env.example .env.local  # fill publishable key
   npm run dev                 # http://localhost:3000
   ```

## Tests
```bash
cd backend && pytest     # uses SQLite + an HS256 test secret, no Supabase needed
```

## API
| Method | Path | Notes |
|---|---|---|
| GET | /api/health | |
| GET | /api/auth/me | current user |
| GET | /api/profile | 404 until created |
| PUT | /api/profile | partial update; `source` = resume/manual/ai tags each field; bumps version, snapshots it, resets approval |
| POST | /api/profile/approve | user confirms profile before automation may use it |
| PUT | /api/profile/review | save a reviewed extraction; edited fields tagged manual, rest resume; approves |
| POST | /api/resumes/upload | multipart `file` (PDF/DOCX, ≤5 MB, magic-byte checked); becomes master |
| GET | /api/resumes | list |
| GET | /api/resumes/{id} · /text · /download | metadata, extracted text, original file |
| POST | /api/resumes/{id}/parse | returns a profile draft + per-field confidence; saves nothing |
| DELETE | /api/resumes/{id} | removes file and record |
| GET / PUT | /api/preferences | filters, search times, time zone |
| GET / POST | /api/sources | company boards followed; POST checks the board exists |
| PATCH / DELETE | /api/sources/{id} | enable/disable, remove |
| POST | /api/jobs/discover | run discovery now |
| GET | /api/jobs?status=&q=&active_only= | discovered / filtered / duplicate, with counts |
| GET | /api/jobs/{id} | full description |
| GET | /api/discovery/runs | run history with stats and per-source errors |
| POST | /api/jobs/{id}/analyze | (re-)score a job against the approved profile |
| GET | /api/jobs/{id}/match | latest score, breakdown, gates, skills, reasons |
| POST | /api/jobs/{id}/review | `decision` eligible/skipped (refused if a hard requirement failed), `feedback` good/bad |
| POST | /api/jobs/analyze-pending | score everything still unanalyzed |
| POST | /api/jobs/{id}/tailor-resume | new tailored version for an eligible / needs-review job |
| GET | /api/tailored-resumes[?job_id=] | list versions |
| GET | /api/tailored-resumes/{id} | content, changes, warnings, reports |
| GET | /api/tailored-resumes/{id}/download?format=pdf\|docx | file |
| POST | /api/tailored-resumes/{id}/report | flag inaccurate content |
| GET · POST · DELETE | /api/applications/{id}/outcomes[/{outcome_id}] | record recruiter contact, interviews, rejections, offers (submitted applications only) |
| GET · POST | /api/account/export · /api/account/delete | download all your data as a zip; delete all your data (confirm with email) |
| GET | /api/analytics/overview · daily · weekly · platforms · companies · match-distribution · failures · responses | dashboard data (counted in your time zone) |
| POST | /api/applications/queue | queue a job with a tailored resume |
| GET | /api/applications[?status=] · /{id} · /{id}/events | list, detail, audit trail |
| PUT | /api/applications/{id}/status | manual update (submitted / acknowledged / failed, note required) |
| POST | /api/applications/{id}/cancel · /retry | |
| POST | /api/agent/register · GET /api/agents · DELETE /api/agents/{id} | pair / list / revoke agents |
| | /api/agent/heartbeat, /tasks, /tasks/{id}/claim, /resume, /progress, /preflight, /awaiting-user, /complete, /fail | agent-only (`X-Agent-Token`) |

## Resume extraction
`EXTRACTOR=heuristic` (default) uses rules and section headings, no AI needed.
`EXTRACTOR=ollama` uses a local model ([Ollama](https://ollama.com), e.g. `ollama pull llama3.1:8b`), then drops any
skill, employer, school, project or certification not literally found in the resume. If Ollama is down it falls back to rules.
Fields are marked "Check this" or "Not found" in the review screen; location and work authorization are never guessed.
Resume files are stored locally under `STORAGE_DIR` (local-first, PRD 13.2).

## Job discovery
Sources are company boards on [Greenhouse](https://developers.greenhouse.io/job-board) and
[Lever](https://github.com/lever/postings-api), both public, documented listing APIs (no scraping, no login).
Add a company in Settings using the board name from its careers URL.

Each run: fetch every followed board → normalize → upsert (unique per source + job id) → link to the user →
mark cross-source duplicates (same company + title + location) → apply filters (reasons stored, unknown values never reject)
→ mark jobs no longer on the board as closed. A failing board makes the run `partial`, not failed.

Scheduling: set `ENABLE_SCHEDULER=true`. A one-minute tick runs each user's slots (default 09:00, 13:00, 18:00 in their
time zone) once each; a slot missed by up to 30 minutes still runs. Run a single API worker when the scheduler is on.

## Design choices worth knowing
- **Provenance:** `field_sources` records whether each field came from the resume, the user, or AI (PRD 5.1).
- **Versioning:** every edit writes an immutable `candidate_profile_versions` snapshot so tailored resumes can cite the exact facts used (PRD 5.6).
- **Approval gate:** any edit sets `is_approved=false`; later phases must refuse automation on an unapproved profile.
- **Isolation:** every query filters by the token's user id; RLS adds a second layer.

## Matching (Phase 4)
The score is an **internal job-fit estimate, not an employer's ATS score**.

- Parse the description (no AI): required vs preferred skills (section headings + "nice to have"/"a plus"), years, degree,
  entry-level signals, and hard requirements (work authorization, visa sponsorship, "must be based in", licences/clearance).
- Score: required skills 30, relevant experience 25, technical skills 20 (listed + shown in experience/projects),
  responsibilities 15 (similarity of your experience to the duties), education 10.
- Hard gates are separate from the score. A failed gate always skips the job; an unknown one (e.g. your work authorization
  isn't in your profile) sends it to **Needs review**. Everything else: score ≥ threshold (default 70, set in Settings) → Eligible.
- Freshers: on entry-level roles, internships and projects count; no professional experience isn't disqualifying.
- Each result stores the profile version and `model_version`; re-analysis keeps history.
- `EMBEDDER=ollama` uses local embeddings (`ollama pull nomic-embed-text`) for the responsibilities part; default is lexical.

Check accuracy against labelled examples: `python -m app.services.matching.evaluate tests/data/match_cases.json`.
Add real postings you've judged to that file to grow the set.

## Resume tailoring (Phase 5)
Eligible jobs get a tailored resume automatically after matching (job status `resume_generated`); you can also generate one
from the job panel. Every version is kept and linked to the profile version, master resume, match result and job.

- Default (`TAILOR=deterministic`): skills the job asks for first, skill names in the job's wording when it's the same
  skill (e.g. "Postgres" for PostgreSQL), most relevant projects (top 4) and bullets first. Names, companies, titles,
  dates, degrees and certifications are copied verbatim.
- `TAILOR=ollama`: also rewords the summary and bullets. Each rewrite is fact-checked and dropped (original kept, warning
  shown) if it mentions a skill, number or credential that isn't in your profile.
- Every change is listed with a reason in the preview. Output: PDF and DOCX, single column for ATS readability.
- Your master resume file is never modified.

## Applications and the desktop agent (Phase 6)
States: queued → in progress → (awaiting user action) → submitted → acknowledged, or failed / expired. Every change
is logged with time, actor and reason. **Submitted** needs evidence: the confirmation page text and URL the agent saw,
or your note when you mark it yourself.

- Turn automation on in Settings (off by default). Choose review mode (you click Submit, default) or auto.
- Daily limit (default 30, max 30) counts only submissions, resets at midnight in your time zone, and is rechecked
  right before each submit along with: automation on, job still open, not already applied to the same role.
- Tasks have 10-minute leases and a 72-hour lifetime. If the agent vanishes before submitting, the task is re-queued;
  if it vanishes while submitting, you're asked to check instead (no double submissions).
- See `agent/README.md` for setup and what the agent will and won't fill.

## Dashboard (Phase 7)
`/dashboard` shows today's counts (discovered, analyzed, eligible, resumes, submitted, pending, failed, skipped), daily and
weekly trends, match-score distribution, applications by company and platform, failure reasons, and responses.
Every number is counted from recorded events. Interviews, rejections and offers show **Unknown** until you record an outcome
(Phase 8), never 0. Each chart has a "Show table" toggle.

## Outcome tracking (Phase 8)
Open a submitted application on `/applications` and add outcomes: recruiter contact, assessment, interview invited or done,
rejected, offer, offer accepted or declined, withdrawn. Each has a date (not in the future) and an optional note, and is
written to the application's audit trail. Dashboard counts are applications with at least one outcome of that kind.
Email reading (Gmail) is **not** built: `gmail.readonly` is a restricted scope that needs Google verification, and reading
a mailbox needs its own privacy review first.

## Your data and security (Phase 9)
Settings → Your data: download a zip of everything stored about you, or delete it all. Deleting keeps your Supabase sign-in
account. See `docs/SECURITY.md` for what is protected and the known gaps (no rate limiting, no retention job yet).
