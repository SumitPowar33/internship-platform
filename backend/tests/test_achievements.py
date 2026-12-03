from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import (
    AIMessage, Certificate, Enrollment, Program, Quiz, QuizAttempt, Resource, ResourceProgress, Submission, Task,
    Track, Viva,
)
from app.seed import run_seed
from app.services import gamification as g

NOW = datetime(2026, 12, 3, 20, 0, tzinfo=g.IST)


def d(days_ago: int, hour: int = 12) -> datetime:
    return (NOW - timedelta(days=days_ago)).replace(hour=hour)


# ---------- streak maths ----------

@pytest.mark.parametrize("days,expected", [
    (set(), (0, 0)),
    ({0}, (1, 1)),
    ({1, 2, 3}, (3, 3)),          # not studied yet today: yesterday's streak still counts
    ({0, 1, 2, 5, 6, 7, 8}, (3, 4)),
    ({2, 3}, (0, 2)),             # missed yesterday: streak broken
])
def test_streaks(days, expected):
    today = date(2026, 12, 3)
    assert g.streaks({today - timedelta(days=x) for x in days}, today) == expected


def test_days_use_india_time():
    late = datetime(2026, 12, 2, 19, 0, tzinfo=g.ZoneInfo("UTC"))  # 00:30 on 3 Dec in India
    assert g._day(late) == date(2026, 12, 3)


# ---------- summary from real data ----------

@pytest.fixture
def student_world(db, make_user):
    run_seed(db, env="production")
    student = make_user("s@x.com")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    e = Enrollment(user_id=student.id, program_id=program.id, status="active", start_date=date(2026, 11, 1))
    db.add(e)
    db.flush()
    tasks = list(db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no)))
    return {"student": student, "e": e, "tasks": tasks, "track": track}


def sub(db, w, week, status="approved", score=8, ago=1, sha=None):
    s = Submission(enrollment_id=w["e"].id, task_id=w["tasks"][week - 1].id, url="https://github.com/s/r",
                   status=status, score=score if status == "approved" else None,
                   reviewed_at=d(ago) if status != "pending" else None, commit_sha=sha)
    s.created_at = d(ago, 9)
    db.add(s)
    db.flush()
    return s


def test_xp_badges_and_streak(db, student_world):
    w = student_world
    s = w["student"]
    sub(db, w, 1, "changes_requested", ago=6)
    first = sub(db, w, 1, score=10, ago=5, sha="a" * 40)
    for week in (2, 3, 4):
        sub(db, w, week, ago=5 - week + 1)
    db.add(Viva(submission_id=first.id, status="answered", questions=[], answers=[], ai_use="some",
                commit_sha="a" * 40, answered_at=d(5)))
    db.add(AIMessage(user_id=s.id, role="user", content="hi", created_at=d(0)))  # study day, no XP
    quiz = db.scalar(select(Quiz))
    if quiz:
        db.add(QuizAttempt(quiz_id=quiz.id, user_id=s.id, answers=[], score=4, time_taken_ms=1, created_at=d(0)))
    db.flush()

    out = g.summary(db, s.id, now=NOW)
    approved_xp = (100 + 100) + 3 * (100 + 80)
    expected = approved_xp + 5 * g.XP_SUBMITTED + g.XP_VIVA + ((g.XP_QUIZ + 20) if quiz else 0)
    assert out.xp == expected
    assert out.level == expected // 500 + 1 and out.level_xp == expected % 500
    # active 6, 5, 4, 3, 2 days ago and today; yesterday missed
    assert out.streak == 1 and out.longest_streak == 5 and out.active_today
    assert out.last_7_days == [True, True, True, True, True, False, True]
    earned = {b["key"] for b in out.badges if b["earned"]}
    assert {"first_approved", "perfect_ten", "fixed_it", "explained_code", f"skill:{w['track'].title}"} <= earned
    assert not {"five_approved", "certified", "streak_7", "honest_ai"} & earned
    assert out.recent[0].at >= out.recent[-1].at and len(out.recent) <= 10


def test_new_student_has_nothing(db, student_world):
    out = g.summary(db, student_world["student"].id, now=NOW)
    assert (out.xp, out.level, out.streak, out.active_today) == (0, 1, 0, False)
    assert not any(b["earned"] for b in out.badges) and out.recent == []


def test_resources_certificate_and_revoked(db, student_world):
    w = student_world
    s = w["student"]
    resources = db.scalars(select(Resource).limit(10)).all()
    for i, r in enumerate(resources):
        db.add(ResourceProgress(user_id=s.id, resource_id=r.id, done_at=d(i % 2)))
    cert = Certificate(enrollment_id=w["e"].id, code="IF-PY-TEST1234", issued_at=d(0))
    db.add(cert)
    db.flush()
    out = g.summary(db, s.id, now=NOW)
    earned = {b["key"] for b in out.badges if b["earned"]}
    assert "certified" in earned and ("bookworm" in earned) == (len(resources) >= 10)
    assert out.xp == g.XP_CERTIFICATE + g.XP_RESOURCE * len(resources)
    cert.revoked = True
    db.flush()
    assert "certified" not in {b["key"] for b in g.summary(db, s.id, now=NOW).badges if b["earned"]}


def test_other_students_work_does_not_count(db, student_world, make_user):
    w = student_world
    sub(db, w, 1)
    other = make_user("o@x.com")
    assert g.summary(db, other.id, now=NOW).xp == 0


# ---------- API ----------

def test_api_for_student_only(client, auth_header, db, student_world, make_user):
    sub(db, student_world, 1, ago=0)
    r = client.get("/api/me/achievements", headers=auth_header(student_world["student"]))
    assert r.status_code == 200
    body = r.json()
    assert body["xp"] == 100 + 80 + g.XP_SUBMITTED and len(body["last_7_days"]) == 7
    assert {"key", "title", "how", "earned"} <= set(body["badges"][0])
    assert client.get("/api/me/achievements", headers=auth_header(make_user("m@x.com", "mentor"))).status_code == 403
    assert client.get("/api/me/achievements").status_code == 401
