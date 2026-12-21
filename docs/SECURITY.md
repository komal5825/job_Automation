# Security and privacy notes (Phase 9)

This is a self-review by the developer, not an independent audit. Get one before real users.

## What is in place
- **Auth:** Supabase JWTs verified on every route (JWKS or HS256). Backend never sees passwords.
- **Isolation:** every query is scoped by `user_id`; cross-user access returns 404 (tests cover applications, outcomes, export).
- **Agent tokens:** random, shown once, only SHA-256 stored, revocable. Excluded from export. `desktop_agents` has RLS with no policy.
- **Uploads:** PDF/DOCX only, magic-byte check, 5 MB cap, stored under a per-user directory, path traversal guarded in `storage.path_for`.
- **Automation:** off by default, daily cap 30, never ticks consent boxes, stops at login/OTP/CAPTCHA, no portal passwords stored.
- **Careers links:** the server opens user-typed links only on public http(s) addresses and default ports, re-checked on every redirect, with a 2 MB cap.
- **Job board search:** off without `APIFY_TOKEN`. Once a day per source, 3 sources per user, a spend cap on every run. Sends only job titles, country and location to Apify. LinkedIn, Naukri and Indeed jobs are never auto-applied.
- **Headers:** `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.
- **Data rights:** `GET /api/account/export` (zip: data.json + files). `POST /api/account/delete` (type your email) removes all rows and files.
- **Secrets:** Supabase key only in `frontend/.env.local` (gitignored).

## Known gaps (decide before a wider pilot)
1. **No rate limiting** on the API. Put it behind a gateway or add `slowapi`.
2. **Delete keeps the Supabase Auth account.** Removing it needs the service-role key or the dashboard; the backend deliberately holds no such key.
3. **Resume text is stored in plain DB columns and local disk.** Use disk/DB encryption at rest in production; move files to private Supabase Storage.
4. **No retention job.** Old tasks, events and `discovery_runs` are kept forever. Add a purge policy once real volume exists.
5. **Backups:** deleted data may persist in Supabase backups until they roll off.
6. **Agent pairing token** lives in the OS keyring; a compromised machine can use it until revoked.
7. **No dependency audit in CI** (`pip-audit`, `npm audit`).
8. **Gmail tracking not built.** It needs restricted-scope verification and its own privacy review.
9. **DNS rebinding:** a careers link is checked before the request, which resolves the name again. Route these downloads through an egress proxy before opening the app to untrusted users.
10. **Job board search spends the operator's money and breaks some boards' terms.** Every signed-in user shares one `APIFY_TOKEN`, and removing and re-adding a source allows another run that day. Set a monthly spend limit in Apify, and get the terms question reviewed before other people use it.
