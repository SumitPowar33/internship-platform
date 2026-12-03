from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import Enrollment, Notification, Program, Submission, Task, Track, Viva
from app.services.ai import AIProviderError
from app.services.skills import SKILLS, skill_scores, task_skills, weakest


@pytest.fixture
def world(db, make_user):
    from app.seed import run_seed

    run_seed(db, env="production")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    mentor, other = make_user("m@x.com", "mentor"), make_user("m2@x.com", "mentor")
    student = make_user("s@x.com")
    e = Enrollment(user_id=student.id, program_id=program.id, status="active", mentor_id=mentor.id,
                   start_date=date.today() - timedelta(days=15))  # week 3
    db.add(e)
    db.flush()
    tasks = list(db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no)))
    # make weeks 1-2 clearly about testing and files, with a weak testing score
    tasks[0].title, tasks[0].brief = "Unit test a calculator", "Write pytest tests and debug failures."
    tasks[1].title, tasks[1].brief = "CSV file report", "Read a CSV file and write a JSON summary."
    now = datetime.now(timezone.utc)
    db.add(Submission(enrollment_id=e.id, task_id=tasks[0].id, url="https://github.com/s/a", status="changes_requested"))
    weak = Submission(enrollment_id=e.id, task_id=tasks[0].id, url="https://github.com/s/a", status="approved", score=5, reviewed_at=now)
    db.add(weak)
    db.add(Submission(enrollment_id=e.id, task_id=tasks[1].id, url="https://github.com/s/b", status="approved", score=9, reviewed_at=now))
    db.flush()
    db.add(Viva(submission_id=weak.id, status="answered", questions=[], ai_score=4, answered_at=now))
    db.flush()
    return {"mentor": mentor, "other": other, "student": student, "e": e, "tasks": tasks}


def test_task_skills_tagging(world):
    assert "Testing and debugging" in task_skills(world["tasks"][0])
    assert "Files and data handling" in task_skills(world["tasks"][1])


def test_scores_and_weakest(db, world):
    scores = {s.skill: s for s in skill_scores(db, world["e"])}
    # (5 - 0.5 for one change request) * 0.8 + 4 * 0.2 = 4.4
    assert scores["Testing and debugging"].score == 4.4 and scores["Files and data handling"].score == 9.0
    assert scores["Security"].score is None
    assert weakest(list(scores.values())).skill == "Testing and debugging"
    assert weakest([s for s in scores.values() if s.skill != "Testing and debugging"]) is None  # 9.0 is not weak


def test_mentor_flow_draft_save_student_sees_it(client, auth_header, world, db):
    eid, m = world["e"].id, world["mentor"]
    body = client.get(f"/api/mentor/students/{eid}/skills", headers=auth_header(m)).json()
    sug = body["suggestion"]
    assert sug["week_no"] == 3 and sug["skill"] == "Testing and debugging" and "4.4/10" in sug["reason"]
    alt = client.post(f"/api/mentor/students/{eid}/adapt", headers=auth_header(m), json={"week_no": 3, "skill": sug["skill"]}).json()
    assert "focus: Testing and debugging" in alt["title"]
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(world["student"])).json()
    assert tasks[2]["tailored_reason"] is None  # a draft changes nothing

    saved = client.put(f"/api/mentor/students/{eid}/swaps/3", headers=auth_header(m),
                       json={k: alt[k] for k in ("title", "brief", "deliverables", "reason", "skill")})
    assert saved.status_code == 200
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(world["student"])).json()
    assert tasks[2]["title"] == alt["title"] and tasks[2]["brief"] == alt["brief"] and tasks[2]["tailored_reason"]
    assert tasks[2]["id"] == world["tasks"][2].id  # submissions still go to the original task
    assert db.scalar(select(Notification).where(Notification.user_id == world["student"].id, Notification.link.like("%#week-3")))
    again = client.get(f"/api/mentor/students/{eid}/skills", headers=auth_header(m)).json()
    assert again["swaps"][0]["week_no"] == 3 and again["suggestion"]["week_no"] == 4

    assert client.delete(f"/api/mentor/students/{eid}/swaps/3", headers=auth_header(m)).status_code == 204
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(world["student"])).json()
    assert tasks[2]["title"] == world["tasks"][2].title and tasks[2]["tailored_reason"] is None


def test_cannot_swap_started_or_past_weeks(client, auth_header, world):
    eid, m = world["e"].id, world["mentor"]
    body = {"title": "New title", "brief": "A brief that is long enough", "deliverables": "", "reason": "", "skill": ""}
    assert client.put(f"/api/mentor/students/{eid}/swaps/1", headers=auth_header(m), json=body).status_code == 409
    assert client.post(f"/api/mentor/students/{eid}/adapt", headers=auth_header(m), json={"week_no": 2, "skill": "Security"}).status_code == 409
    assert client.post(f"/api/mentor/students/{eid}/adapt", headers=auth_header(m), json={"week_no": 3, "skill": "Juggling"}).status_code == 422


def test_access(client, auth_header, world):
    eid = world["e"].id
    assert client.get(f"/api/mentor/students/{eid}/skills", headers=auth_header(world["other"])).status_code == 404
    assert client.get(f"/api/mentor/students/{eid}/skills", headers=auth_header(world["student"])).status_code == 403
    mine = client.get(f"/api/me/skills/{eid}", headers=auth_header(world["student"])).json()
    assert {s["skill"] for s in mine} >= {"Testing and debugging", "Files and data handling"}
    assert all(s["score"] is not None for s in mine)
    assert client.get(f"/api/me/skills/{eid}", headers=auth_header(world["other"])).status_code == 403


def test_ai_down_and_junk(client, auth_header, world, monkeypatch):
    eid, m = world["e"].id, world["mentor"]

    class Down:
        def complete(self, *a, **k):
            raise AIProviderError("x")

    monkeypatch.setattr("app.services.skills.get_llm", lambda: Down())
    assert client.post(f"/api/mentor/students/{eid}/adapt", headers=auth_header(m), json={"week_no": 3, "skill": "Security"}).status_code == 503

    class Junk:
        def complete(self, *a, **k):
            return "not json"

    monkeypatch.setattr("app.services.skills.get_llm", lambda: Junk())
    alt = client.post(f"/api/mentor/students/{eid}/adapt", headers=auth_header(m), json={"week_no": 3, "skill": "Security"}).json()
    assert "(focus: Security)" in alt["title"] and "Extra focus this week: Security." in alt["brief"]


def test_all_skills_have_keywords():
    assert all(words for words in SKILLS.values())
