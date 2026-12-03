import random
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.services.fairness as F
from app.models import Enrollment, FairnessCheck, Program, Submission, Task, Track


class Always:
    def random(self):
        return 0.0


@pytest.fixture
def world(db, make_user):
    from app.seed import run_seed

    run_seed(db, env="production")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    m1, m2, m3 = make_user("m1@x.com", "mentor"), make_user("m2@x.com", "mentor"), make_user("m3@x.com", "mentor")
    student = make_user("s@x.com")
    e = Enrollment(user_id=student.id, program_id=program.id, status="active", mentor_id=m1.id, start_date=date.today(), unlock_all=True)
    db.add(e)
    db.flush()
    tasks = list(db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no)))
    return {"m1": m1, "m2": m2, "m3": m3, "admin": make_user("a@x.com", "admin"), "student": student, "e": e, "tasks": tasks}


def submit_and_review(client, auth_header, w, week, score=8, decision="approved"):
    sid = client.post(f"/api/tasks/{w['tasks'][week - 1].id}/submissions", headers=auth_header(w["student"]),
                      json={"url": f"https://github.com/s/w{week}"}).json()["id"]
    r = client.post(f"/api/mentor/submissions/{sid}/review", headers=auth_header(w["m1"]),
                    json={"decision": decision, "score": score, "feedback": "Good structure and clear names overall."})
    assert r.status_code == 200, r.text
    return sid


def test_sampled_review_goes_blind_to_another_mentor(client, auth_header, world, db, monkeypatch):
    monkeypatch.setattr(F, "_rng", Always())
    sid = submit_and_review(client, auth_header, world, 1, score=9)
    c = db.scalar(select(FairnessCheck).where(FairnessCheck.submission_id == sid))
    assert c.first_mentor_id == world["m1"].id and c.second_mentor_id == world["m2"].id and c.first_score == 9
    queue = client.get("/api/mentor/second-reviews", headers=auth_header(world["m2"])).json()
    assert len(queue) == 1 and queue[0]["url"].endswith("/w1")
    assert "score" not in queue[0] and "student" not in str(queue[0]).lower()  # blind
    assert client.get("/api/mentor/second-reviews", headers=auth_header(world["m1"])).json() == []

    assert client.post(f"/api/mentor/second-reviews/{c.id}", headers=auth_header(world["m3"]), json={"score": 5}).status_code == 404
    assert client.post(f"/api/mentor/second-reviews/{c.id}", headers=auth_header(world["m2"]), json={"score": 6}).status_code == 204
    assert client.post(f"/api/mentor/second-reviews/{c.id}", headers=auth_header(world["m2"]), json={"score": 7}).status_code == 409
    assert db.get(Submission, sid).score == 9  # the student's result never changes

    sid2 = submit_and_review(client, auth_header, world, 2)
    c2 = db.scalar(select(FairnessCheck).where(FairnessCheck.submission_id == sid2))
    assert c2.second_mentor_id == world["m2"].id  # m2's queue is empty again; lowest id wins the tie


def test_load_spreads_across_mentors(db, world):
    sub = Submission(enrollment_id=world["e"].id, task_id=world["tasks"][0].id, url="https://github.com/a/b",
                     status="approved", score=7)
    sub2 = Submission(enrollment_id=world["e"].id, task_id=world["tasks"][1].id, url="https://github.com/a/c",
                      status="approved", score=7)
    db.add_all([sub, sub2])
    db.flush()
    a = F.maybe_sample(db, sub, world["m1"], rng=Always())
    db.flush()
    b = F.maybe_sample(db, sub2, world["m1"], rng=Always())
    assert {a.second_mentor_id, b.second_mentor_id} == {world["m2"].id, world["m3"].id}
    assert F.maybe_sample(db, sub, world["m1"], rng=Always()) is None  # once per submission


def test_not_sampled_most_of_the_time(db, world):
    sub = Submission(enrollment_id=world["e"].id, task_id=world["tasks"][0].id, url="https://github.com/a/b", status="approved", score=7)
    db.add(sub)
    db.flush()
    rng = random.Random(1)
    hits = sum(1 for _ in range(2000) if rng.random() < F.SAMPLE_RATE)
    assert 60 < hits < 140  # about 5%
    assert F.maybe_sample(db, sub, world["m1"], rng=type("R", (), {"random": lambda self: 0.99})()) is None


def test_no_second_mentor_available(db, world):
    for m in ("m2", "m3"):
        world[m].is_active = False
    sub = Submission(enrollment_id=world["e"].id, task_id=world["tasks"][0].id, url="https://github.com/a/b", status="approved", score=7)
    db.add(sub)
    db.flush()
    assert F.maybe_sample(db, sub, world["m1"], rng=Always()) is None


def test_admin_stats_and_labels(client, auth_header, world, db):
    now = datetime.now(timezone.utc)
    for week, (score, status_, second) in enumerate([(9, "approved", 6), (9, "approved", 7), (8, "approved", 6), (4, "changes_requested", None)], 1):
        s = Submission(enrollment_id=world["e"].id, task_id=world["tasks"][week - 1].id, url="https://github.com/a/b",
                       status=status_, score=score, reviewed_by=world["m1"].id, reviewed_at=now)
        s.created_at = now - timedelta(hours=week * 10)
        db.add(s)
        db.flush()
        if second is not None:
            db.add(FairnessCheck(submission_id=s.id, first_mentor_id=world["m1"].id, first_score=score,
                                 second_mentor_id=world["m2"].id, second_score=second, done_at=now))
    db.flush()
    rows = {r["name"]: r for r in client.get("/api/admin/mentor-stats", headers=auth_header(world["admin"])).json()}
    m1 = rows[world["m1"].name]
    assert m1["reviews"] == 4 and m1["average_score"] == 7.5 and m1["changes_rate"] == 0.25
    assert m1["median_hours"] == 25.0 and m1["checks_done"] == 3 and m1["average_gap"] == 2.33 and m1["label"] == "lenient"
    assert rows[world["m2"].name]["label"] == "not enough data" and rows[world["m2"].name]["reviews"] == 0
    assert client.get("/api/admin/mentor-stats", headers=auth_header(world["m1"])).status_code == 403
    assert client.get("/api/mentor/second-reviews", headers=auth_header(world["student"])).status_code == 403
