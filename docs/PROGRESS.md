# PROGRESS

**Working branch:** `dev`
**Estimated MVP completion:** 96% (the rest needs company registration, payments and staging approval)

## Done
- [x] Requirements (BA): `docs/01-requirements.md`
- [x] System design, API outline, data model, security model: `docs/02-system-design.md`
- [x] Repo rules: `CLAUDE.md`
- [x] Backend skeleton: config, DB session, health endpoint, first tests, `scripts/test-all.sh`
- [x] 1. Models for all 16 tables + Alembic migration `0001` (pgvector, `EMBEDDING_DIM`); test that models match migrations.
- [x] 2. Auth: register (13+ only, guardian email + consent under 18, adults' guardian data dropped), argon2id login, JWT (role read from DB, not token), 5-failures/15-min login limit, `/auth/me`, `require_role`, CSP/HSTS/security headers, CORS.
- [x] 3. Seed (`python -m app.seed`, idempotent): 7 tracks, 14 programs, 252 tasks, 143 questions, free launch quiz, demo users only in dev/test (`DEMO_PASSWORD`).
- [x] 4. Tracks API (`/api/tracks`, `/api/tracks/{slug}` with 24-week curriculum) + skill test (10 random approved questions, no answers sent, 30-min limit, reuse open attempt, level placement wording).
- [x] 5. Enrolments (`pending_payment` → admin activate, `ManualPaymentProvider`), one open enrolment per track, weekly unlocking (`unlock_all` for testing), https-only submissions, one pending at a time, resubmit after changes requested.
- [x] 6. Mentor queue (assigned students only; admin sees all), review (0–10, feedback ≥10 chars, approved/changes_requested), audit log, enrolment auto-completes when every task is approved, admin assigns mentor.
- [x] 7. AI layer (`app/services/ai`): providers mock (default) / ollama / anthropic / openai via httpx, embeddings mock / ollama / openai; knowledge docs → chunks → pgvector; `/api/ai/chat` (enrolled students, staff any track, sources, 30/day by India day, 2,000-char limit, graded-work refusal, `<source>` data wrapping); mentor `/ai-draft` (never saves); admin `/admin/knowledge`, `/admin/ai/generate-questions` (drafts only) and `/admin/questions/{id}/approve`.
- [x] 8. Certificates: claim when completed, `IF-<TRACK>-XXXXXXXX` codes, PDF with QR (owner/admin; 410 if revoked), public `/api/public/verify/{code}` (no email), admin revoke with reason, LinkedIn add-to-profile link.
- [x] 9. Quizzes: public list (always `entry: free`), signed start token (server timing), one attempt, rank on submit, leaderboard with short names ("Priya D."), live SSE stream `/leaderboard/stream` (poll 2 s, heartbeat, 15-min reconnect).
- [x] 10. Admin API: stats (revenue = price of active + completed), users (create mentor/admin, deactivate, no self-lockout), enrolments list/cancel, tracks (new ones hidden), programs, tasks (no delete once submitted), questions (text immutable; retire to draft), quizzes (no fee field, tz-aware times). Test checks every `/api/admin` route is admin-only.
- [x] 11. Resources library (migration `0002`): `/api/resources` for students of started tracks up to their current week (staff see all), filters (week, kind), search, done marks (PUT/DELETE `/done`), mentors/admins add/edit/remove links (https only, soft delete); each resource is copied into the AI knowledge base and kept in sync.
- [x] 12. Notifications (migration `0003`): program started, week unlocked (created lazily, deduped, skipped when `unlock_all`), feedback received / changes requested, certificate ready, new published quiz (all students, once); list + unread count, mark read / read all; SSE `/api/notifications/stream` with the Bearer header (web app must use fetch streaming, not EventSource).
- [x] 13. Web app (`frontend/`, React 19 + Vite + TypeScript + React Router): design tokens from the approved screens, phone tab bar / desktop top nav per role, live notification bell (fetch-streamed SSE), pages: home, tracks, track (join), sign-up (guardian fields under 18, under-13 blocked), log in (safe `next`), skill test, dashboard, weekly tasks + submit + feedback, resources (filters, search, done), AI mentor chat (sources, messages left), certificates (claim, PDF, LinkedIn), public verify, quizzes + live leaderboard, mentor review queue (AI draft), admin (stats, confirm payments). 18 Vitest tests. Admin content screens are item 13b.
- [x] 13b. Admin screens: enrolments (confirm payment, assign mentor, cancel), users (create mentor/admin, enable/disable, search), content (publish/hide track, edit weekly tasks, approve AI question drafts with the answer shown, add notes for the AI mentor), quiz builder (times sent in UTC, no fee field), resources editor for mentors and admins (`/staff/resources`). 4 more frontend tests.
- [x] 17. Concept Lab (migration `0004`): `concepts` table (track, week, steps with hotspot positions, model URL, AR/VR flags); public `/api/concepts` (published only), admin create/edit; seeded lessons "How login with JWT works" and "How RAG answers your question"; self-made glTF models from `scripts/make_models.py` (no paid assets, ~16–95 KB, table-sized in AR); web viewer with `<model-viewer>` (rotate/zoom, numbered hotspots, step card, View in AR on supported phones, steps as text for screen readers). VR headset mode (F20) still later.
- [x] 22 (prepared, NOT deployed). Staging files: `deploy/docker-compose.staging.yml` (HTTPS via Caddy, DB without public port, restart policies), `deploy/Caddyfile.staging` (web pages behind a tester password, noindex, HSTS; API not gated because Bearer tokens and basic auth share one header), `deploy/.env.staging.example`, `deploy/deploy.sh` (checks settings, backs up, builds, waits for health, optional seed), `deploy/backup.sh` (daily, keeps 14, restore with confirmation), runbook `docs/06-staging.md`; CI validates the compose file and Caddyfile.
- [x] 14. DevOps: `backend/Dockerfile` (non-root, healthcheck, migrates on start), `frontend/Dockerfile` + `Caddyfile` (static + `/api` proxy with SSE flushing, CSP), `docker-compose.yml` (pgvector/pgvector:pg16), GitHub Actions `ci.yml` (lint, all tests, pip-audit, npm audit, Docker builds), README run guide. First CI run green.
- [x] 15. Security pass: test that all 49 private endpoints return 401 without a token, admin-only matrix (item 10), sign-up limit 10/hour per IP, 1 MB request cap at the proxy, security headers on error responses, pip-audit and npm audit clean (3 Dec 2026).
- [x] 16. Docs: `docs/03-ui-design.md`, `docs/04-ai-design.md`, `docs/05-marketing-plan.md`.

- [x] 23. Own-your-code viva (F63) + AI-use honesty (F71): GitHub repo read at the exact commit (public repos only, size/file limits, no tests touch the network), 3 snippets, AI questions, 15-minute single attempt, AI-use statement, AI draft score shown only to mentors as a hint. Student page `/viva/:id`; mentor queue shows answers. Works in every track: notebooks are read as code cells only, DevOps files (Dockerfile, YAML, Terraform, nginx, Makefile) count as code, and live sites, dashboards, reports, private or empty repos get a project viva (questions from the task brief and the student's notes). GitHub busy/down or AI failures can be retried.
- [x] 24. Signed evidence certificate (F64): at claim, each week's approved work (task, link, commit, mentor score, review date, first attempt, viva taken, AI use) is frozen, SHA-256 hashed and Ed25519 signed. `/verify/:code` shows the table and the signature check; public key at `/api/public/evidence-key`. The AI hint score is not part of the evidence. `EVIDENCE_SIGNING_KEY` is required in staging/production.
- [x] 18. Gamification (F23, F24): XP, levels, daily streak (India time) and badges, all worked out from real activity (no stored points, nothing to buy or win, no XP leaderboard). Dashboard card + `/achievements`.
- [x] 19. Public portfolio (F36): opt-in `/p/<handle>`; approved projects, scores, viva type, valid certificates; no email/DOB/guardian/feedback text; under-18s by first name only. Migration 0006.
- [x] 20. Mentor student progress (F42) with early warning (no activity 5+ days, never started, changes not resubmitted); 1–5 ratings for tasks and resources (F62) with anonymous admin summary, lowest first (migration 0007); dark mode (F53) following the phone setting or a saved choice.
- [x] 21. Community and live: doubt forum per track (upvotes, accepted answer by asker or mentor, staff hide, 20 posts/day, students shown as first name + initial) (F31); live class schedule with Meet/Zoom/Jitsi/Teams/Webex links only, join button 10 min before start, students notified (F29); installable app (manifest, icons, service worker) with free Web Push sent after commit, only to real browser push services (F27). Migration 0008. Push is off until `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY` are set.
- [x] 25. Virtual company sprints (F65): squads of 2–4 students in one GitHub repo; the AI product manager drafts tickets from a week's task and the mentor picks which go on the board; take ticket → pull request in the squad repo → rotating peer reviewer approves or asks for changes; tickets done and reviews done per member. Migration 0009.
- [x] 26. Grading fairness (F70): ~5% of reviews get a blind second score from the least-loaded other mentor (never changes the student's result); admin page with reviews, average score, changes rate, median hours to review, and leniency label after 3 checks. Migration 0010.
- [x] 27. Ask my portfolio (F68): opt-in (needs public portfolio); visitors ask, the AI answers only from mentor-reviewed weeks and certificates with [P1] citations to projects and commits; personal questions refused; invalid citations dropped; 10 questions/hour per visitor, 200/day per portfolio. Migration 0011.
- [x] 28. Your own project in 3D (F67): rule-based architecture layers (UI, API, logic, data, notebooks, tests, build/deploy) from the repo's file list (no file contents, no AI), cached 10 min per submission, 3D stack with turn and flat view; students, their mentor and admins. Migration 0012.
- [x] 29. Adaptive tasks (F72): keyword skill tags per task; skill scores from mentor scores, change requests and viva AI hints; suggestion for the next unsubmitted week; AI drafts a tailored version that the mentor edits and saves (or undoes); student sees "Tailored for you" and skill bars. Submissions stay on the original task. Migration 0013.
- [x] F60 Download my data + delete account (DPDP): `/account`; JSON export of the user's own records (never correct answers or other people's data); deletion needs password + "DELETE"; admins cannot self-delete; audit rows kept without the person.

## Next (build in this order; each item with its tests)
Nothing left in the MVP build plan. Candidates designed on the canvas (3 Dec), waiting for Sumit to pick: repo health check, parent view, exam pause, job post match, office-hours booking, revision cards, daily standup.


### After launch (needs Sumit: company registration, paid services or legal text)
- Review-time guarantee (F69): automatic partial refund via Razorpay if no review in 72 h, public stats page.
- Break-and-fix incident labs (F66): isolated sandbox per student (paid servers), injected faults, timed debugging.
Razorpay payments (F47), GST invoices (F49), coupons/referrals (F48), refund flow (F50), Google/OTP login (F3), Hindi + Marathi (F52), plagiarism check (F56), and the "Later" items in the feature checklist.

### Feature checklist and screen designs
- Feature numbers (F1–F72) come from Sumit's feature checklist (3 Dec 2026). He chose 41 of the first 62, then added all 10 unique features F63–F72 (51 in total).
- Screen designs (3 Dec 2026, phone, 390 px): Home, Free skill test, Student dashboard, AI mentor, Certificate, Concept Lab, 3D concept viewer, AR in your room, RAG explained in 3D, Resources library. Look: charcoal `#1F2937` with orange accent `#F97316` (text links `#C2410C`), background `#F7F6F3`, Space Grotesk headings, Inter body text, 12–16 px rounded corners, 44 px minimum touch targets, bottom tab bar on phones.

## Blocked
- Nothing yet.

## Notes for later sessions
- Login rate limiter is in memory (one API process). Move it to the database or Redis before running several processes.
- Postgres in the cloud workspace sometimes stops between commands: run `sudo pg_ctlcluster 16 main start` if tests fail with "connection refused".
- Backend coverage gate is 95% (raised from 80% on 3 Dec 2026).
- Live streams (quiz leaderboard, notifications) poll the database every 2–3 s per open connection. Fine for the MVP; switch to Postgres LISTEN/NOTIFY or Redis pub/sub when traffic grows.

## Decisions taken for Sumit (reversible)
- Stack: React + Vite + TS / FastAPI / PostgreSQL + pgvector (Sumit chose this, 20 Nov 2026).
- AI: pluggable provider, `mock` by default (Sumit chose this, 20 Nov 2026).
- Tracks: Sumit's four + Generative AI, Cybersecurity, Data Analytics & SQL (high 2026 demand).
- Brand name: **InternForge** (Sumit asked for an internship-related name, 3 Dec 2026). `internforge.in` was available on 3 Dec 2026 (not bought; `.com` is taken). Set via `APP_NAME`; the repo name stays `internship-platform`.
- Embedding dimension 384 for mock; changing provider later needs re-embedding.
- The GitHub repo's default branch is `master` (created with a README). Work goes on `dev`;
  never push to `master`/`main`.

## Questions for Sumit
1. Approve staging? It needs the domain internforge.in and one small server (about ₹500–1,500 a month), plus a DNS record. Steps are in `docs/06-staging.md`. Nothing is deployed until you say yes.

## Session log
- 2026-11-20 — Project started: requirements, system design, rules, backend skeleton. Tests: PASS.
- 2026-12-03 — Repo created on GitHub; starting files pushed to `dev`. Tests: PASS.
- 2026-12-03 — Brand name set to InternForge. Tests: PASS.
- 2026-12-03 — Feature plan: 41 features chosen; added resources library, real-time notifications, live leaderboard, Concept Lab (3D/AR), gamification, portfolio, community items to Next. Tests: PASS.
- 2026-12-03 — Built items 1–6 (models + migration, auth, seed, tracks + skill test, enrolment + tasks + submissions, mentor review). Tests: 150 passed, coverage 99%. Next: item 7 (AI layer).
- 2026-12-03 — Built items 7–10 (AI layer, certificates, quizzes + live leaderboard, admin API). Tests: 292 passed, coverage 99%. Next: item 11 (resources library).
- 2026-12-03 — Built items 11–12 (resources library, real-time notifications). Fixed a flaky quiz test (one red commit was pushed and fixed minutes later). Tests: 326 passed, coverage 99%. Next: item 13 (frontend).
- 2026-12-03 — Phase 1 built in a live session with Sumit: items 13–16 (web app, Docker + CI, security pass, docs). Tests: backend 381 passed (coverage 99%), frontend 18 passed; CI green. Next: 13b (admin screens), then 17 (Concept Lab).
- 2026-12-03 — Live session: built 13b (admin screens) and 17 (Concept Lab 3D/AR). Estimated MVP 72%: staging preparation (item 22) is now due and needs Sumit's approval before any deploy.
- 2026-12-03 — Item 22 prepared (staging files, scripts, runbook, CI check). Waiting for Sumit's approval and server before any deploy.
- 2026-12-03 — Live session: built 23 (own-your-code viva + AI-use statement) and 24 (signed evidence certificates), migration 0005, `cryptography` added. All tests green. Before staging: generate and back up `EVIDENCE_SIGNING_KEY` (losing it means new certificates get a new key id; old ones stay checkable only with the old key).
- 2026-12-03 — Viva now covers every track (notebooks, DevOps files, project viva for non-code links). Evidence records `viva: code|project`.
- 2026-12-03 (night) — Built 18 gamification, 19 public portfolio, 20 mentor progress + ratings + dark mode. Migrations 0006, 0007. All tests green.
- 2026-12-03 (night) — Built 21 forum + live classes + push. Migration 0008.
- 2026-12-03 (night) — Built 25 virtual company sprints and 26 grading fairness. Migrations 0009, 0010.
- 2026-12-04 (night) — Built 27 ask my portfolio, 28 own project in 3D, 29 adaptive tasks. Migrations 0011–0013. Every planned build item is done; only after-launch items remain.
- 2026-12-04 (night) — Built F60 data export + account deletion.
