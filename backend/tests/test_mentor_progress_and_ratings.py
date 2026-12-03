from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AIMessage, Enrollment, Program, Resource, Submission, Task, Track


@pytest.fixture
def world(db, make_user):
    from app.seed import run_seed

    run_seed(db, env="production")
    mentor, other_mentor, admin = make_user("m@x.com", "mentor"), make_user("m2@x.com", "mentor"), make_user("a@x.com", "admin")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    today = date.today()
    busy, idle, fresh = make_user("busy@x.com"), make_user("idle@x.com"), make_user("fresh@x.com")
    rows = {}
    for u, started in ((busy, 20), (idle, 20), (fresh, 1)):
        e = Enrollment(user_id=u.id, program_id=program.id, status="active", mentor_id=mentor.id,
                       start_date=today - timedelta(days=started))
        db.add(e)
        db.flush()
        rows[u.email] = e
    tasks = list(db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no)))
    now = datetime.now(timezone.utc)
    s = Submission(enrollment_id=rows["busy@x.com"].id, task_id=tasks[0].id, url="https://github.com/b/1",
                   status="approved", score=8, reviewed_at=now)
    s.created_at = now - timedelta(days=1)
    db.add(s)
    db.add(Submission(enrollment_id=rows["busy@x.com"].id, task_id=tasks[1].id, url="https://github.com/b/2"))
    old = Submission(enrollment_id=rows["idle@x.com"].id, task_id=tasks[0].id, url="https://github.com/i/1",
                     status="changes_requested")
    old.created_at = now - timedelta(days=9)
    db.add(old)
    db.add(AIMessage(user_id=busy.id, role="user", content="q", created_at=now))
    db.flush()
    return {"mentor": mentor, "other_mentor": other_mentor, "admin": admin, "rows": rows, "tasks": tasks,
            "busy": busy, "idle": idle, "track": track, "program": program}


# ---------- mentor progress ----------

def test_mentor_sees_assigned_students_with_warnings_first(client, auth_header, world):
    rows = client.get("/api/mentor/students", headers=auth_header(world["mentor"])).json()
    assert [r["student_name"] for r in rows][0] == "Idle"
    idle = rows[0]
    assert idle["needs_attention"] and "No activity for 9 days" in idle["reason"] and idle["days_inactive"] == 9
    busy = next(r for r in rows if r["student_name"] == "Busy")
    assert (busy["approved"], busy["waiting_review"], busy["average_score"]) == (1, 1, 8.0)
    assert busy["needs_attention"] is False and busy["last_active"] == date.today().isoformat()
    fresh = next(r for r in rows if r["student_name"] == "Fresh")
    assert fresh["needs_attention"] is False and fresh["last_active"] is None  # started yesterday


def test_never_started_after_five_days_is_flagged(client, auth_header, world, db):
    world["rows"]["fresh@x.com"].start_date = date.today() - timedelta(days=6)
    db.flush()
    rows = client.get("/api/mentor/students", headers=auth_header(world["mentor"])).json()
    fresh = next(r for r in rows if r["student_name"] == "Fresh")
    assert fresh["needs_attention"] and "since the program started 6 days ago" in fresh["reason"]


def test_detail_per_week(client, auth_header, world):
    eid = world["rows"]["busy@x.com"].id
    body = client.get(f"/api/mentor/students/{eid}", headers=auth_header(world["mentor"])).json()
    assert body["weeks"][0]["status"] == "approved" and body["weeks"][0]["score"] == 8
    assert body["weeks"][1]["status"] == "pending" and body["weeks"][2]["status"] == "not_started"
    assert len(body["weeks"]) == world["program"].total_weeks


def test_access(client, auth_header, world):
    eid = world["rows"]["busy@x.com"].id
    assert client.get("/api/mentor/students", headers=auth_header(world["other_mentor"])).json() == []
    assert client.get(f"/api/mentor/students/{eid}", headers=auth_header(world["other_mentor"])).status_code == 404
    assert client.get(f"/api/mentor/students/{eid}", headers=auth_header(world["admin"])).status_code == 200
    assert len(client.get("/api/mentor/students", headers=auth_header(world["admin"])).json()) == 3
    assert client.get("/api/mentor/students", headers=auth_header(world["busy"])).status_code == 403


# ---------- ratings ----------

def rate(client, auth_header, user, kind, target_id, stars, comment=""):
    return client.put("/api/ratings", headers=auth_header(user),
                      json={"kind": kind, "target_id": target_id, "stars": stars, "comment": comment})


def test_rate_task_and_change_it(client, auth_header, world):
    t = world["tasks"][0].id
    assert rate(client, auth_header, world["busy"], "task", t, 2, "  Brief   unclear ").json()["comment"] == "Brief unclear"
    assert rate(client, auth_header, world["busy"], "task", t, 4).json()["stars"] == 4
    mine = client.get("/api/ratings/me?kind=task", headers=auth_header(world["busy"])).json()
    assert mine == [{"kind": "task", "target_id": t, "stars": 4, "comment": ""}]


def test_cannot_rate_locked_or_foreign_items(client, auth_header, world, make_user):
    last = world["tasks"][-1].id  # far in the future
    assert rate(client, auth_header, world["busy"], "task", last, 5).status_code == 404
    outsider = make_user("out@x.com")
    assert rate(client, auth_header, outsider, "task", world["tasks"][0].id, 5).status_code == 404
    assert rate(client, auth_header, outsider, "resource", 999999, 5).status_code == 404


@pytest.mark.parametrize("stars", [0, 6])
def test_stars_range(client, auth_header, world, stars):
    assert rate(client, auth_header, world["busy"], "task", world["tasks"][0].id, stars).status_code == 422


def test_resource_rating_and_admin_summary(client, auth_header, world, db):
    res = Resource(track_id=world["track"].id, week_no=1, kind="video", title="Intro video", url="https://example.com/v")
    db.add(res)
    db.flush()
    assert rate(client, auth_header, world["busy"], "resource", res.id, 5).status_code == 200
    rate(client, auth_header, world["busy"], "task", world["tasks"][0].id, 1, "Too hard for week 1")
    rate(client, auth_header, world["idle"], "task", world["tasks"][0].id, 3)
    rows = client.get("/api/admin/ratings", headers=auth_header(world["admin"])).json()
    assert rows[0]["kind"] == "task" and rows[0]["average"] == 2.0 and rows[0]["count"] == 2
    assert rows[0]["low_count"] == 1 and rows[0]["comments"] == ["Too hard for week 1"]
    assert rows[-1]["kind"] == "resource" and rows[-1]["average"] == 5.0
    assert "Busy" not in str(rows)  # anonymous
    assert client.get("/api/admin/ratings", headers=auth_header(world["mentor"])).status_code == 403
    assert client.get("/api/ratings/me?kind=task", headers=auth_header(world["mentor"])).status_code == 403
