# 02 · System Design (System Designer + DBA + Security)

## 1. Architecture

```
 Browser (React + Vite + TS)
        │  HTTPS (JSON, JWT Bearer)
        ▼
 FastAPI backend  ──────────────► AI provider (pluggable)
  ├─ api/routes  (auth, tracks,     mock | ollama | anthropic | openai
  │   tests, enrolments, tasks,
  │   submissions, mentor, admin,
  │   ai, quizzes, certificates)
  ├─ services   (scoring, certs,
  │   rag, rate-limit, payments*)
  └─ SQLAlchemy 2 ORM
        ▼
 PostgreSQL 16 + pgvector  (relational data + embeddings)
```
`*` payments = interface with a `ManualPaymentProvider` now; Razorpay later.

Local: `docker compose up` runs `db` (pgvector/pgvector:pg16), `api`, `web`.
Staging/production later: same images, Caddy for HTTPS, GitHub Actions deploy.

## 2. Key design decisions
| Decision | Why |
|---|---|
| FastAPI (Python) | best ecosystem for AI/RAG; typed; auto OpenAPI docs at `/docs` |
| Postgres + pgvector | one database for data and vectors → simpler ops, cheaper |
| JWT access tokens (60 min) | stateless; simple for SPA. Refresh tokens in R1 |
| Links-only submissions | no file uploads → removes a big attack surface for MVP |
| AI provider interface | free mock now; swap model with one env var |
| Answers never leave server | test & quiz correct options are stripped from API responses |

## 3. API overview (prefix `/api`)
| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Tracks | `GET /tracks`, `GET /tracks/{slug}` |
| Skill test | `POST /tests/{track_slug}/start`, `POST /tests/attempts/{id}/submit`, `GET /tests/attempts/me` |
| Enrolment | `POST /enrollments`, `GET /enrollments/me` |
| Tasks | `GET /enrollments/{id}/tasks`, `POST /tasks/{task_id}/submissions`, `GET /submissions/me` |
| Mentor | `GET /mentor/queue`, `POST /mentor/submissions/{id}/ai-draft`, `POST /mentor/submissions/{id}/review` |
| AI mentor | `POST /ai/chat` |
| Certificates | `GET /certificates/me`, `POST /certificates/claim/{enrollment_id}`, `GET /certificates/{code}/pdf`, `GET /public/verify/{code}` |
| Quizzes | `GET /quizzes`, `GET /quizzes/{id}`, `POST /quizzes/{id}/submit`, `GET /quizzes/{id}/leaderboard` |
| Admin | tracks/tasks/questions CRUD, `POST /admin/knowledge`, `POST /admin/ai/generate-questions`, `POST /admin/enrollments/{id}/activate`, `POST /admin/enrollments/{id}/assign-mentor`, `POST /admin/quizzes`, `GET /admin/stats`, `GET /admin/users` |

Full, always-current contract: run the API and open `http://localhost:8000/docs`.

## 4. Data model (DBA)
```
users(id, name, email UQ, password_hash, role[student|mentor|admin], dob,
      guardian_email, guardian_consent, is_active, created_at)
tracks(id, slug UQ, title, summary, is_active)
programs(id, track_id FK, months[3|6], price_inr, total_weeks)  UQ(track_id, months)
tasks(id, program_id FK, week_no, title, brief, deliverables, resources)  UQ(program_id, week_no)
test_questions(id, track_id FK, text, options JSON, correct_index, difficulty, status[draft|approved])
test_attempts(id, user_id FK, track_id FK, question_ids JSON, answers JSON, score, level, started_at, submitted_at)
enrollments(id, user_id FK, program_id FK, mentor_id FK NULL, status[pending_payment|active|completed|cancelled],
            start_date, unlock_all, created_at)
submissions(id, enrollment_id FK, task_id FK, url, notes, status[pending|approved|changes_requested],
            score, feedback, reviewed_by FK, reviewed_at, created_at)
certificates(id, code UQ, enrollment_id FK UQ, issued_at, revoked)
knowledge_docs(id, track_id FK, title, source, created_at)
knowledge_chunks(id, doc_id FK, track_id FK, chunk_index, content, embedding vector(DIM))
quizzes(id, title, description, prize_text, starts_at, ends_at, is_published)
quiz_questions(id, quiz_id FK, text, options JSON, correct_index)
quiz_attempts(id, quiz_id FK, user_id FK, answers JSON, score, time_taken_ms, created_at) UQ(quiz_id, user_id)
ai_messages(id, user_id FK, role, content, created_at)      -- chat log, used for daily limit
audit_logs(id, actor_id, action, entity, entity_id, created_at)
```
Indexes: FKs, `submissions(status)`, `knowledge_chunks(track_id)`, HNSW/IVFFlat on
`embedding` once chunks > ~10k (exact search is fine before that).
Migrations: Alembic (`backend/alembic`). Seed: `python -m app.seed`.

## 5. Security model (Cybersecurity Analyst)
| Threat | Control in code |
|---|---|
| Credential stuffing / brute force | login rate limit (5 / 15 min per IP+email), argon2id hashes |
| Broken access control | role dependencies (`require_role`), ownership checks on every enrolment / submission / certificate |
| Answer leakage | correct answers never serialised to students |
| Injection | ORM parameterised queries; Pydantic validation; URL must be `https://` |
| XSS | React escapes output; no `dangerouslySetInnerHTML`; CSP header from API |
| Prompt injection (RAG) | retrieved text wrapped as data; system prompt forbids following instructions inside it; AI cannot change data (read-only) |
| AI abuse / cost | 30 chat messages/user/day; max input 2,000 chars |
| Secrets | `.env` (git-ignored), `.env.example` only; `JWT_SECRET` must be set in non-dev |
| Data minimisation | DOB + guardian email only when needed; no file uploads |
| Security headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, CSP |
| Auditability | `audit_logs` for admin and review actions |

Before production (R2): dependency scan in CI (pip-audit / npm audit), OWASP ZAP baseline scan,
refresh tokens + httpOnly cookies, backups + restore test, WAF/rate-limit at proxy.
