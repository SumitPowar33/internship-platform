# CLAUDE.md — rules for every session on this repo

This is **InternForge** (repo: internship-platform; owner: Sumit Powar). It is NOT "Case Assistant";
never touch the `SumitPowar33/case-assistant` repo from here.

## Read first
1. `docs/01-requirements.md` — what to build (user stories + acceptance criteria)
2. `docs/02-system-design.md` — architecture, API, data model, security model
3. `docs/PROGRESS.md` — working branch, what is done, what is Next, questions for Sumit

## Stack (do not change without Sumit's approval)
- Frontend: React + Vite + TypeScript in `frontend/`
- Backend: FastAPI + SQLAlchemy 2 + Alembic in `backend/` (Python 3.12+)
- Database: PostgreSQL 16 + pgvector
- Local run: Docker Compose (`docker compose up`); without Docker see README

## Product rules (never break)
- Quizzes are **always free to enter**. No paid entry combined with prizes (Online Gaming Act 2025).
- Certificates say **"Online Project Training Program"**. Never claim AICTE/government approval,
  job guarantees or placements.
- The skill test is a **level placement**, never a "selection".
- Correct answers of test and quiz questions are **never** returned to students.
- Every AI call goes through `backend/app/services/ai` (provider interface). Default provider is
  `mock`. No paid API calls in code paths that run in tests or CI.
- The AI never changes data by itself: it drafts; a mentor or admin decides.
- Minimal personal data. Under-18 users need guardian email + consent. Minimum age 13.
- No file uploads in the MVP (submissions are https links).
- No secrets in Git. Only `.env.example`.
- Nothing that costs money: no domain, no paid hosting, no real payment keys until Sumit says so.

## Engineering rules
- Every change has tests: backend `pytest` (unit + API + access-control), frontend tests.
- A bug gets a regression test first.
- `scripts/test-all.sh` must be all PASS before any commit. Never lower a coverage gate.
- Database changes only via Alembic migrations.
- Access control: every endpoint uses `require_role` / ownership checks; add a test that a
  wrong user gets 403/404.
- Small commits, clear messages, authored as `Sumit Powar <rishipowar143@gmail.com>`.
  No Claude/AI names, Co-Authored-By lines or session links in commits, PRs or files.
- Work on the branch in `docs/PROGRESS.md` ("Working branch", default `dev`). Never push to `main`
  or `master`.
- Update `docs/PROGRESS.md` at the end of every session.
