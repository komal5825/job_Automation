# ATS System

AI-assisted job discovery and application tracking. Done so far: Phase 1 (scaffold, auth, candidate profile) and Phase 2 (resume upload, extraction, review).
See [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md) for phases 1-9 and open decisions.

```
backend/    FastAPI + SQLAlchemy 2 + Alembic (modular monolith)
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

## Resume extraction
`EXTRACTOR=heuristic` (default) uses rules and section headings, no AI needed.
`EXTRACTOR=ollama` uses a local model ([Ollama](https://ollama.com), e.g. `ollama pull llama3.1:8b`), then drops any
skill, employer, school, project or certification not literally found in the resume. If Ollama is down it falls back to rules.
Fields are marked "Check this" or "Not found" in the review screen; location and work authorization are never guessed.
Resume files are stored locally under `STORAGE_DIR` (local-first, PRD 13.2).

## Design choices worth knowing
- **Provenance:** `field_sources` records whether each field came from the resume, the user, or AI (PRD 5.1).
- **Versioning:** every edit writes an immutable `candidate_profile_versions` snapshot so tailored resumes can cite the exact facts used (PRD 5.6).
- **Approval gate:** any edit sets `is_approved=false`; later phases must refuse automation on an unapproved profile.
- **Isolation:** every query filters by the token's user id; RLS adds a second layer.
