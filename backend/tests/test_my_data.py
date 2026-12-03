from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.models import AIMessage, AuditLog, Enrollment, Program, QuizAttempt, Submission, Task, TestAttempt, Track, User, Viva


@pytest.fixture
def world(db, make_user):
    from app.seed import run_seed

    run_seed(db, env="production")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    s = make_user("priya@x.com")
    s.dob, s.guardian_email = date(2010, 1, 1), "parent@x.com"
    e = Enrollment(user_id=s.id, program_id=program.id, status="active", start_date=date.today())
    db.add(e)
    db.flush()
    task = db.scalar(select(Task).where(Task.program_id == program.id, Task.week_no == 1))
    sub = Submission(enrollment_id=e.id, task_id=task.id, url="https://github.com/p/g", status="approved", score=8,
                     feedback="Nice", reviewed_at=datetime.now(timezone.utc))
    db.add(sub)
    db.flush()
    db.add(Viva(submission_id=sub.id, status="answered", questions=[{"question": "What does f do?", "code": "x"}],
                answers=["It adds"], ai_use="some"))
    db.add(AIMessage(user_id=s.id, role="user", content="How do loops work?"))
    db.add(TestAttempt(user_id=s.id, track_id=track.id, question_ids=[1, 2], answers=[0, 1], score=1, level="beginner",
                       submitted_at=datetime.now(timezone.utc)))
    other = make_user("other@x.com")
    db.add(AIMessage(user_id=other.id, role="user", content="Someone else's secret question"))
    db.flush()
    return {"s": s, "other": other, "e": e}


def test_export_has_my_data_only(client, auth_header, world):
    r = client.get("/api/me/export", headers=auth_header(world["s"]))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["profile"]["email"] == "priya@x.com" and body["profile"]["guardian_email"] == "parent@x.com"
    sub = body["enrollments"][0]["submissions"][0]
    assert sub["score"] == 8 and sub["viva"]["answers"] == ["It adds"] and sub["viva"]["questions"] == ["What does f do?"]
    assert body["ai_mentor_messages"][0]["content"] == "How do loops work?"
    assert body["skill_tests"] == [{"level": "beginner", "score": 1, "submitted_at": body["skill_tests"][0]["submitted_at"]}]
    text = r.text
    assert "Someone else's secret" not in text and "password" not in text and "correct" not in text


def test_delete_account(client, auth_header, world, db):
    s = world["s"]
    h = auth_header(s)
    eid = world["e"].id
    assert client.post("/api/me/delete", headers=h, json={"password": "Passw0rd!", "confirm": "delete"}).status_code == 422
    assert client.post("/api/me/delete", headers=h, json={"password": "wrong", "confirm": "DELETE"}).status_code == 403
    assert client.post("/api/me/delete", headers=h, json={"password": "Passw0rd!", "confirm": "DELETE"}).status_code == 204
    db.expire_all()
    assert db.scalar(select(User).where(User.email == "priya@x.com")) is None
    assert db.scalar(select(Enrollment).where(Enrollment.id == eid)) is None
    assert db.scalar(select(AIMessage).where(AIMessage.content == "How do loops work?")) is None
    log = db.scalar(select(AuditLog).where(AuditLog.action == "account.delete"))
    assert log is not None and log.actor_id is None  # action kept, person unlinked
    assert db.scalar(select(AIMessage).where(AIMessage.content == "Someone else's secret question")) is not None
    assert client.get("/api/me/export", headers=h).status_code == 401  # token no longer works


def test_admin_cannot_self_delete(client, auth_header, make_user):
    a = make_user("a@x.com", "admin")
    r = client.post("/api/me/delete", headers=auth_header(a), json={"password": "Passw0rd!", "confirm": "DELETE"})
    assert r.status_code == 409


def test_anonymous(client):
    assert client.get("/api/me/export").status_code == 401
    assert client.post("/api/me/delete", json={"password": "x", "confirm": "DELETE"}).status_code == 401
