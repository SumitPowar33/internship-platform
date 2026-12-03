"""XP, daily streaks and badges, worked out from what the student already did.

Nothing here is stored: every number comes from submissions, reviews, quizzes, resources,
vivas and certificates, so it cannot drift or be gamed by calling an endpoint. XP and badges
are only for motivation. They never buy anything, never affect a mentor's score and there is
no XP leaderboard or prize (quizzes keep their own free leaderboard).

Days are counted in India time, since that is where our students are.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AIMessage, Certificate, Enrollment, Program, QuizAttempt, ResourceProgress, Submission, Task,
    TestAttempt, Track, Viva,
)

IST = ZoneInfo("Asia/Kolkata")
XP_PER_LEVEL = 500

XP_APPROVED = 100  # + 10 per mentor score point
XP_SUBMITTED = 10
XP_QUIZ = 20  # + 5 per correct answer
XP_RESOURCE = 5
XP_VIVA = 25
XP_SKILL_TEST = 30
XP_CERTIFICATE = 200


@dataclass(frozen=True)
class Badge:
    key: str
    title: str
    how: str


BADGES = [
    Badge("first_approved", "First project approved", "Get one weekly task approved by your mentor"),
    Badge("five_approved", "Five projects", "Get 5 tasks approved"),
    Badge("perfect_ten", "Perfect 10", "Score 10/10 on a task"),
    Badge("fixed_it", "Fixed it", "Get a task approved after your mentor asked for changes"),
    Badge("explained_code", "Explained my code", "Answer a viva on your own code"),
    Badge("honest_ai", "Honest about AI", "State your AI use in 3 vivas"),
    Badge("quiz_taker", "Quiz taker", "Play a free quiz"),
    Badge("bookworm", "Bookworm", "Mark 10 resources as done"),
    Badge("streak_7", "7-day streak", "Study 7 days in a row"),
    Badge("streak_30", "30-day streak", "Study 30 days in a row"),
    Badge("certified", "Certified", "Earn a certificate"),
]
SKILL_BADGE_WEEKS = 4  # one skill badge per track after 4 approved weeks


@dataclass
class Event:
    at: datetime
    xp: int
    label: str


@dataclass
class Summary:
    xp: int
    level: int
    level_xp: int
    next_level_xp: int
    streak: int
    longest_streak: int
    active_today: bool
    last_7_days: list[bool]
    badges: list[dict]
    recent: list[Event] = field(default_factory=list)
    last_active: date | None = None


def _day(dt: datetime) -> date:
    return dt.astimezone(IST).date()


def streaks(days: set[date], today: date) -> tuple[int, int]:
    """(current, longest). The current streak survives until the end of today if yesterday counted."""
    longest = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    start = today if today in days else today - timedelta(days=1)
    current = 0
    while start in days:
        current += 1
        start -= timedelta(days=1)
    return current, longest


def summary(db: Session, user_id: int, now: datetime | None = None) -> Summary:
    now = now or datetime.now(IST)
    today = _day(now)
    events: list[Event] = []
    days: set[date] = set()
    earned: set[str] = set()

    # weekly tasks
    rows = db.execute(
        select(Submission, Task, Track)
        .join(Enrollment, Enrollment.id == Submission.enrollment_id)
        .join(Task, Task.id == Submission.task_id)
        .join(Program, Program.id == Task.program_id)
        .join(Track, Track.id == Program.track_id)
        .where(Enrollment.user_id == user_id)
        .order_by(Submission.id)
    ).all()
    approved_per_track: Counter[str] = Counter()
    asked_changes: set[int] = set()
    approved = 0
    for sub, task, track in rows:
        days.add(_day(sub.created_at))
        events.append(Event(sub.created_at, XP_SUBMITTED, f"Submitted week {task.week_no}"))
        if sub.status == "changes_requested":
            asked_changes.add(task.id)
        if sub.status == "approved" and sub.reviewed_at:
            approved += 1
            approved_per_track[track.title] += 1
            events.append(Event(sub.reviewed_at, XP_APPROVED + 10 * (sub.score or 0),
                                f"Week {task.week_no} approved ({sub.score}/10)"))
            if sub.score == 10:
                earned.add("perfect_ten")
            if task.id in asked_changes:
                earned.add("fixed_it")
    if approved >= 1:
        earned.add("first_approved")
    if approved >= 5:
        earned.add("five_approved")

    # vivas
    vivas = db.scalars(
        select(Viva).join(Submission, Submission.id == Viva.submission_id)
        .join(Enrollment, Enrollment.id == Submission.enrollment_id)
        .where(Enrollment.user_id == user_id, Viva.status == "answered", Viva.answered_at.is_not(None))
    ).all()
    for v in vivas:
        days.add(_day(v.answered_at))
        events.append(Event(v.answered_at, XP_VIVA, "Answered a viva"))
        if v.commit_sha:
            earned.add("explained_code")
    if sum(1 for v in vivas if v.ai_use) >= 3:
        earned.add("honest_ai")

    # quizzes, resources, skill tests, certificates
    for q in db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user_id)):
        days.add(_day(q.created_at))
        events.append(Event(q.created_at, XP_QUIZ + 5 * q.score, f"Quiz played ({q.score} correct)"))
        earned.add("quiz_taker")
    resources = db.scalars(select(ResourceProgress.done_at).where(ResourceProgress.user_id == user_id)).all()
    for done in resources:
        days.add(_day(done))
        events.append(Event(done, XP_RESOURCE, "Resource done"))
    if len(resources) >= 10:
        earned.add("bookworm")
    for t in db.scalars(select(TestAttempt).where(TestAttempt.user_id == user_id, TestAttempt.submitted_at.is_not(None))):
        days.add(_day(t.submitted_at))
        events.append(Event(t.submitted_at, XP_SKILL_TEST, "Skill test taken"))
    certs = db.scalars(
        select(Certificate).join(Enrollment, Enrollment.id == Certificate.enrollment_id)
        .where(Enrollment.user_id == user_id, Certificate.revoked.is_(False))
    ).all()
    for c in certs:
        events.append(Event(c.issued_at, XP_CERTIFICATE, "Certificate earned"))
        earned.add("certified")

    # asking the AI mentor counts as a study day, but gives no XP
    for at in db.scalars(select(AIMessage.created_at).where(AIMessage.user_id == user_id, AIMessage.role == "user")):
        days.add(_day(at))

    current, longest = streaks(days, today)
    if longest >= 7:
        earned.add("streak_7")
    if longest >= 30:
        earned.add("streak_30")

    xp = sum(e.xp for e in events)
    badges = [{"key": b.key, "title": b.title, "how": b.how, "earned": b.key in earned} for b in BADGES]
    badges += [
        {"key": f"skill:{name}", "title": f"{name}: {SKILL_BADGE_WEEKS} weeks proven",
         "how": f"{SKILL_BADGE_WEEKS} approved weeks in {name}", "earned": True}
        for name, n in sorted(approved_per_track.items()) if n >= SKILL_BADGE_WEEKS
    ]
    events.sort(key=lambda e: e.at, reverse=True)
    return Summary(
        xp=xp,
        level=xp // XP_PER_LEVEL + 1,
        level_xp=xp % XP_PER_LEVEL,
        next_level_xp=XP_PER_LEVEL,
        streak=current,
        longest_streak=longest,
        active_today=today in days,
        last_7_days=[today - timedelta(days=i) in days for i in range(6, -1, -1)],
        badges=badges,
        recent=events[:10],
        last_active=max(days) if days else None,
    )
