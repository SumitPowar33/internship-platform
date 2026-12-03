# InternForge (internship-platform)

Online project-based internship / training platform: free skill test, 3- and 6-month programs,
weekly mentor-reviewed tasks, an AI mentor that answers from course notes, free quizzes with a live
leaderboard, a resources library, and certificates anyone can verify.

- What to build: `docs/01-requirements.md`
- How it is built: `docs/02-system-design.md`
- Status and next steps: `docs/PROGRESS.md`
- Rules for every change: `CLAUDE.md`

## Run it with Docker (easiest)

```bash
cp .env.example .env                 # set JWT_SECRET to a long random value
docker compose up --build
docker compose exec api python -m app.seed   # first time only: tracks, tasks, questions, a free quiz
```

Open http://localhost:8080. In `ENV=dev` the seed also creates demo users
`admin@internforge.dev`, `mentor@internforge.dev` and `student@internforge.dev`
(password from `DEMO_PASSWORD`, default `Demo@12345`). Never use demo users outside development.

## Run it without Docker

Needs Python 3.12+, Node 22 and PostgreSQL 16 with the `pgvector` extension.

```bash
# database
createuser intern --pwprompt          # password: intern_dev_pw (dev only)
createdb -O intern internship && createdb -O intern internship_test

# API on :8000
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt
cd backend && alembic upgrade head && python -m app.seed && uvicorn app.main:app --reload

# web app on :5173 (forwards /api to :8000)
cd frontend && npm install && npm run dev
```

API docs: http://localhost:8000/docs

## Tests

```bash
./scripts/test-all.sh     # backend (pytest, coverage gate 95%) + frontend build + frontend tests
```

GitHub Actions runs the same on every push, plus lint, dependency audits and Docker image builds.

## AI and payments

- AI runs on the free, offline `mock` provider by default (`AI_PROVIDER=mock`). Switch to `ollama`,
  `anthropic` or `openai` in `.env` only after approval; keys go in `.env`, never in Git.
- Payments use the `manual` provider: an admin confirms payment in the admin page. Razorpay comes later.
