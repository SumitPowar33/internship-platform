# 03 · UI Design (UI Designer)

Screen designs were approved by Sumit on 3 Dec 2026 (phone, 390 px). The web app in `frontend/`
follows them; tokens live in `frontend/src/styles.css`.

## Design system
| Token | Value | Use |
|---|---|---|
| Charcoal | `#1F2937` | hero cards, dark buttons, brand mark |
| Orange | `#F97316` | primary buttons, progress, focus ring |
| Orange text | `#C2410C` | links and active tabs (passes 4.5:1 on white) |
| Ground | `#F7F6F3` | page background |
| Card | `#FFFFFF` + `#E7E5E0` border | cards, inputs |
| Muted text | `#4B5563` | secondary text (passes 4.5:1) |
| Success / warning | `#166534` on `#DCFCE7`, `#9A3412` on `#FFEDD5` | status chips |
| Headings | Space Grotesk 500/700 | |
| Body | Inter 400/500/600, 16 px inputs (no zoom on iPhone) | |
| Radius | 12 px controls, 16 px cards | |
| Touch targets | ≥ 44 px (buttons 48 px) | |

Rules: no gradients, no emoji icons, inline stroke icons only; every icon-only button has an
`aria-label`; never colour alone for status (chips also carry words); keyboard focus always visible.

## Layout
- Phone first. Bottom tab bar under 760 px; top navigation from 760 px. Content max width 960 px.
- Tabs by role: visitor (Home, Tracks, Quizzes, Verify), student (Home, Resources, AI mentor, Quizzes),
  mentor (Reviews, Tracks, Quizzes), admin (Admin, Reviews, Tracks, Quizzes).
- Notification bell with unread badge in the top bar for signed-in users (live).

## Screens (built)
| Screen | Route | Notes |
|---|---|---|
| Home | `/` | hero, free test CTA, tracks, ₹499 / ₹999 |
| Tracks, track page | `/tracks`, `/tracks/:slug` | programs, curriculum, Join |
| Sign up / log in | `/register`, `/login` | guardian fields appear only under 18; under-13 blocked |
| Skill test | `/test/:slug` | one question at a time, timer, "level placement, not a selection" |
| Dashboard | `/dashboard` | week progress, this week's task, recent submissions, AI mentor link |
| Weekly tasks | `/learn/:id` | locked weeks, submit link, mentor feedback |
| Resources | `/resources` | filters, search, done marks |
| AI mentor | `/mentor` | chat with sources, messages left today |
| Certificates | `/certificates` | claim, PDF, LinkedIn, public page |
| Verify | `/verify/:code` | public, no private data |
| Quizzes | `/quizzes`, `/quizzes/:id` | free entry, live leaderboard |
| Mentor reviews | `/mentor/queue` | AI draft, score, approve / request changes |
| Admin | `/admin` | stats, confirm payments |

## Designed, not built yet
Concept Lab, 3D concept viewer, AR view, RAG in 3D (item 17); admin content screens (item 13b);
portfolio, forum, live classes (items 19–21).
