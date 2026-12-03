# PROGRESS

**Working branch:** `dev`
**Estimated MVP completion:** 10%

## Done
- [x] Requirements (BA): `docs/01-requirements.md`
- [x] System design, API outline, data model, security model: `docs/02-system-design.md`
- [x] Repo rules: `CLAUDE.md`
- [x] Backend skeleton: config, DB session, health endpoint, first tests, `scripts/test-all.sh`

## Next (build in this order; each item with its tests)
1. Backend models for all tables in docs/02 section 4 + first Alembic migration (pgvector extension, `EMBEDDING_DIM` from settings).
2. Auth: register (age rules, guardian consent), login (argon2id, JWT, login rate limit), `/auth/me`, `require_role` dependency, security-headers middleware, CORS.
3. Seed script `python -m app.seed`: 7 tracks (Full Stack Web, Python, Data Science & ML, DevOps & Cloud, Generative AI & LLM Apps, Cybersecurity Fundamentals, Data Analytics & SQL), 3- and 6-month programs (₹499/₹999), 12/24 weekly tasks each, 20+ test questions per track, admin + mentor + student demo users (dev only), one free quiz.
4. Tracks API + free skill test (start → 10 random questions without answers → submit → score + level).
5. Enrolments (pending_payment → active via admin; `PaymentProvider` interface with `manual` provider), weekly task unlocking, submissions (https links only), resubmission flow.
6. Mentor: review queue (assigned students only), review (score 0–10, feedback, approve / changes requested), audit log.
7. AI layer: provider interface (mock, ollama, anthropic, openai via httpx), embeddings (mock deterministic, ollama, openai), knowledge docs → chunks → pgvector, RAG mentor chat with sources, daily limit, prompt-injection guard, mentor "Draft feedback with AI", admin "Generate question drafts".
8. Certificates: eligibility, unique code, PDF with QR (reportlab + qrcode), public verify endpoint, revoke.
9. Quizzes: free entry, one attempt, leaderboard (score desc, time asc), prize text.
10. Admin API: CRUD for tracks/programs/tasks/questions/quizzes, activate enrolment, assign mentor, stats, users.
11. Frontend (React + Vite + TS): design tokens, layout, landing, tracks, register/login, skill test, student dashboard, task + submit, AI mentor chat, certificates, public verify page, quizzes + leaderboard, mentor queue + review, admin pages. Mobile-first (360 px). Frontend tests.
12. DevOps: Dockerfiles, `docker-compose.yml` (pgvector/pgvector:pg16, api, web), GitHub Actions CI (lint + tests), `.env.example`, README run instructions.
13. Security pass: dependency audit (pip-audit, npm audit), access-control test matrix, rate limits, CSP.
14. Docs: `docs/03-ui-design.md` (design system + screens), `docs/04-ai-design.md` (RAG), `docs/05-marketing-plan.md` (sales & marketing).
15. At 70–80%: prepare staging deployment files (Caddy, compose.prod) — ask Sumit before deploying anything.

## Blocked
- Nothing yet.

## Decisions taken for Sumit (reversible)
- Stack: React + Vite + TS / FastAPI / PostgreSQL + pgvector (Sumit chose this, 20 Nov 2026).
- AI: pluggable provider, `mock` by default (Sumit chose this, 20 Nov 2026).
- Tracks: Sumit's four + Generative AI, Cybersecurity, Data Analytics & SQL (high 2026 demand).
- Brand name: **InternForge** (Sumit asked for an internship-related name, 3 Dec 2026). `internforge.in` was available on 3 Dec 2026 (not bought; `.com` is taken). Set via `APP_NAME`; the repo name stays `internship-platform`.
- Embedding dimension 384 for mock; changing provider later needs re-embedding.
- The GitHub repo's default branch is `master` (created with a README). Work goes on `dev`;
  never push to `master`/`main`.

## Questions for Sumit
- None right now.

## Session log
- 2026-11-20 — Project started: requirements, system design, rules, backend skeleton. Tests: PASS.
- 2026-12-03 — Repo created on GitHub; starting files pushed to `dev`. Tests: PASS.
- 2026-12-03 — Brand name set to InternForge. Tests: PASS.
