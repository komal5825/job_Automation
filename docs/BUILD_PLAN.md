# ATS System — Build plan (PRD v1.0)

Guiding rule from PRD §20: one reliable end-to-end workflow before more platforms.

## Phase status
| # | Phase | Status | Key deliverables | Exit check |
|---|---|---|---|---|
| 1 | Foundation | **Done (scaffold)** | FastAPI + Next.js + Supabase Auth, users/profile tables, provenance, versioning, approval gate, RLS | 9 backend tests pass; frontend builds |
| 2 | Resume processing | **Done** | Upload to local storage (Supabase Storage optional later); `resumes` table; PDF (pypdf) / DOCX (python-docx) text; LLM extraction behind `ResumeExtractor` interface → `PUT /profile` with `source=resume`; review UI | Upload sample → profile filled, user can correct + approve |
| 3 | Job discovery | **Done** (Greenhouse + Lever) | `jobs` table, `JobSource` plugin interface, normalizer, dedupe key (platform id → canonical URL → company+title+location hash), APScheduler 9/13/18 in user TZ | One source returns normalized, de-duplicated jobs |
| 4 | Matching | **Done** (10/10 on starter labelled set; needs real postings) | Hard gates first, then weighted score (30/25/20/15/10), embeddings for semantic part, fresher rule, `job_matches` w/ `model_version` | Hand-labelled set of ~50 JDs; measure FP/FN |
| 5 | Resume tailoring | **Done** | Generate from profile **version snapshot** only; post-check that every skill/employer/date in output exists in snapshot; DOCX + PDF; `tailored_resumes` | Zero unsupported claims on test set |
| 6 | Desktop agent | **Done** (Python CLI agent; Tauri shell later) | Python agent (Playwright) first, Tauri shell later; register/heartbeat; task lease + idempotency key; pause on CAPTCHA/OTP/unknown field; `automation_tasks`, `desktop_agents` | Agent survives network drop without double submit |
| 7 | Dashboard | **Done** | Daily overview, list, detail, Recharts analytics; unknown stays unknown | All PRD §15 dashboard criteria |
| 8 | Outcomes | **Done (manual)**; Gmail deferred | `application_outcomes` table, outcome API + UI, real dashboard counts. Gmail still pending: Gmail (`gmail.readonly` is a restricted scope → Google verification) only after validation | Ambiguous emails require confirmation |
| 9 | Pilot | **Hardening done**; pilot itself is yours to run | 3-5 users, metrics from §16, deletion/export, security review | |

State machine (§6) and `applications` / `application_events` tables land with Phase 6, with an audit row per transition.

## Recommended answers to open decisions (§19)
1. **Naukri workflows** — Must read [naukri.com/termsconditions](https://www.naukri.com/termsconditions) before Phase 3. No public job-seeker API is known; third-party scrapers exist but that doesn't make it permitted. If automated apply is disallowed, use Naukri for *assisted* apply only (agent pre-fills, user clicks submit). **Your call.**
2. **First career-page ATS** — **Decided: Greenhouse and Lever.** both have public job-board JSON APIs for listings, so discovery is clean and permitted. Recommend starting here so the end-to-end flow isn't blocked on decision 1.
3. **Scheduler** — Local APScheduler inside the backend for MVP (zero cost). Cloud later.
4. **Local models** — Ollama with an ~8B instruct model for extraction; small embedding model (e.g. nomic-embed-text) for similarity. Benchmark on target laptop.
5. **Cloud AI** — Pluggable; opt-in per user, minimum data sent.
6. **Gmail** — Defer; manual tracking first. Readonly scope needs Google app verification.
7. **Retention** — Proposal: tailored resumes 12 months, automation logs 90 days, email-derived data until disconnect.
8. **Configurable daily limit** — Yes, cap at 30 by default, user can lower; raise only within platform limits.
9. **Desktop packaging** — Plain Python CLI agent for MVP; Tauri + sidecar after it works.
10. **Geography** — India, INR, English for MVP.

## Not doing (PRD non-goals)
No CAPTCHA/OTP/MFA bypass, no stored portal passwords (agent uses the user's own browser profile), no fabricated resume content, no blanket applying.
