# 01 · Product Requirements (Business Analyst)

## 1. Product in one line
**InternForge** — an online **project-based internship / training platform** where students take a free skill
test, join a 3-month (₹499) or 6-month (₹999) program in one track, complete weekly real-world
tasks reviewed by mentors, get help from an AI mentor, and earn a **verifiable certificate**.

> Positioning rule: the platform sells *training with real projects and mentor feedback*.
> Certificates say **"Online Project Training Program"**. No AICTE / government / job claims.

## 2. Goals (MVP)
| # | Goal | Measure |
|---|------|---------|
| G1 | Students can discover tracks and take a free skill test | test completion rate |
| G2 | Students enrol and complete weekly tasks | ≥ 50% program completion |
| G3 | Mentors review every submission with real feedback | median review time < 48 h |
| G4 | Certificates are verifiable by anyone | `/verify/<code>` works publicly |
| G5 | Free quizzes drive sign-ups | quiz → sign-up conversion |
| G6 | AI mentor answers track questions from course content | answers cite sources |

## 3. Out of scope for now (later, as agreed)
Real payments (Razorpay), domain, production hosting, legal review, mobile app, emails via a paid
provider. The code has **interfaces** for these so they plug in later.

## 4. User roles
| Role | Can do |
|------|--------|
| Visitor | See landing, tracks, quizzes list, verify a certificate |
| Student | Register, skill test, enrol, see tasks, submit work, AI mentor chat, quizzes, view certificates |
| Mentor | Review queue, AI-drafted feedback, approve / request changes |
| Admin | Everything: tracks, programs, tasks, questions, knowledge docs (RAG), quizzes, mentors, mark enrolment paid, issue certificates, stats |

## 5. Tracks at launch
Based on 2026 Indian hiring-demand reporting (Generative AI, Data Analytics/SQL, Python, Cloud,
DevOps, Cybersecurity, Full Stack listed as most sought-after):

1. Full Stack Web Development
2. Python Development
3. Data Science & Machine Learning
4. DevOps & Cloud
5. Generative AI & LLM Apps *(added: top demand)*
6. Cybersecurity Fundamentals *(added: top demand)*
7. Data Analytics & SQL *(added: top demand)*

Each track has two programs: **3 months (12 weekly tasks)** and **6 months (24 weekly tasks)**.

## 6. User stories (MVP) with acceptance criteria

### Visitor / Student
- **US-1 Register** — As a student I register with name, email, password, date of birth.
  - AC: password ≥ 8 chars with letter+number; email unique; if age < 18, a parent/guardian
    consent checkbox and guardian email are required; minimum age 13.
- **US-2 Login** — AC: JWT issued; 5 failed attempts / 15 min / IP+email → temporarily blocked.
- **US-3 Browse tracks** — AC: list of active tracks with both programs and prices.
- **US-4 Free skill test** — AC: 10 random questions of the track; answers not sent to browser;
  result = score + level (Beginner < 40%, Intermediate 40–74%, Advanced ≥ 75%). Wording:
  "level placement", never "selected".
- **US-5 Enrol** — AC: student picks program; enrolment status `pending_payment`; admin (later:
  payment webhook) moves it to `active`; one active enrolment per track.
- **US-6 Weekly tasks** — AC: tasks unlock one week at a time from the start date
  (admin can unlock all for testing); task shows brief, deliverables, resources.
- **US-7 Submit work** — AC: GitHub/live URL (https only) + notes; resubmission allowed when
  "changes requested"; history kept.
- **US-8 AI mentor chat** — AC: answers only from the student's track content (RAG) with source
  titles; refuses to write full graded-task solutions; 30 messages/day limit.
- **US-9 Certificate** — AC: auto-eligible when all tasks approved; unique code; PDF with QR to
  the public verify page; shows name, track, duration, dates, "Online Project Training Program".
- **US-10 Free quiz** — AC: free entry, one attempt per quiz, leaderboard by score then time;
  prize text shown; no fee is ever charged for a quiz (Online Gaming Act 2025).

### Mentor
- **US-11 Review queue** — AC: list of pending submissions for mentor's assigned students.
- **US-12 AI draft feedback** — AC: mentor clicks "Draft with AI", edits, then submits score
  (0–10), feedback, and decision (approved / changes requested). AI never auto-approves.

### Admin
- **US-13 Content management** — tracks, programs, tasks, test questions.
- **US-14 Knowledge base** — upload markdown/text per track → chunked + embedded for RAG.
- **US-15 AI question drafts** — generate MCQ drafts from knowledge base; admin approves before use.
- **US-16 Quizzes** — create quiz, questions, start/end time, prize text.
- **US-17 Operations** — mark enrolment paid, assign mentor, issue/revoke certificate, view stats.

### Added 3 Dec 2026 (feature checklist)
- **US-18 Resources library** — AC: per track and week, list videos, cheat sheets, PDFs, practice
  and links (https only, no uploads); filter by kind; search by title; student marks done;
  mentor/admin add, edit, remove; only enrolled students see paid-track resources.
- **US-19 Real-time notifications** — AC: bell with unread count updates without reload (SSE);
  events: feedback received, changes requested, task unlocked, certificate ready, quiz starting;
  a user only ever receives their own events (tested).
- **US-20 Live quiz leaderboard** — AC: open leaderboards update within 5 s of a submission;
  shows rank, display name and score only (no email); entry stays free.
- **US-21 Concept Lab (3D/AR)** — AC: list of concepts per track; 3D viewer with rotate/zoom and
  numbered steps (Back/Next); "View in AR" works on supported phones and is hidden where not
  supported; text alternative of every step for screen readers; first concepts: JWT login, RAG.
- **US-22 Gamification** — AC: XP for approved tasks, finished quizzes and resources; daily
  streak; badges; no paid entry, no cash value.
- **US-23 Portfolio page** — AC: off by default; when on, public page lists approved projects,
  mentor scores and certificate links; never shows email, DOB or guardian details.
- **US-24 Community and live** — AC: doubt forum per track with upvotes and mentor-marked
  answers, report button, mentor/admin can hide posts; live class schedule with join links;
  installable web app with opt-in push notifications.
- **US-25 Ratings, mentor progress view, dark mode** — AC: students rate tasks/resources 1–5;
  mentors see each assigned student's weekly progress; dark mode passes WCAG AA contrast.

## 7. Non-functional requirements
- Mobile-first UI; pages usable on 360 px wide screens.
- p95 API latency < 300 ms (non-AI endpoints) on a small VPS.
- Personal data minimised; under-18 data handled with guardian consent (India DPDP Act).
- All secrets via environment variables; no secrets in Git.
- Works fully offline from paid services: AI uses `mock` provider by default.

## 8. Release plan
| Release | Contents | Gate |
|---------|----------|------|
| R0 (this) | Local MVP: all user stories, mock AI, mock payment | tests pass locally |
| R1 | Real AI provider, polish, pilot batch content | 70–80% done → deploy staging |
| R2 | Payments, domain, legal pages reviewed, production | lawyer + CA check |
