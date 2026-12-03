from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.models import Certificate, Enrollment, Program, Submission, Task, Track, Viva
from app.routers.portfolio import public_name
from app.seed import run_seed


@pytest.fixture
def world(db, make_user):
    run_seed(db, env="production")
    s = make_user("priya@x.com")
    s.name = "Priya Deshmukh"
    s.dob = date(2000, 5, 1)
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    e = Enrollment(user_id=s.id, program_id=program.id, status="active", start_date=date(2026, 9, 1))
    db.add(e)
    db.flush()
    tasks = list(db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no)))
    now = datetime.now(timezone.utc)
    db.add(Submission(enrollment_id=e.id, task_id=tasks[0].id, url="https://github.com/p/old", status="changes_requested"))
    ok = Submission(enrollment_id=e.id, task_id=tasks[0].id, url="https://github.com/p/game", status="approved",
                    score=9, reviewed_at=now, feedback="Private mentor note")
    db.add_all([ok, Submission(enrollment_id=e.id, task_id=tasks[1].id, url="https://github.com/p/wip", status="pending")])
    db.flush()
    db.add(Viva(submission_id=ok.id, status="answered", questions=[], commit_sha="c" * 40, answered_at=now))
    db.add(Certificate(enrollment_id=e.id, code="IF-PY-PORTF0L1"))
    other = db.scalar(select(Program).where(Program.track_id == track.id, Program.id != program.id))
    e2 = Enrollment(user_id=s.id, program_id=other.id, status="completed", start_date=date(2026, 1, 1))
    db.add(e2)
    db.flush()
    db.add(Certificate(enrollment_id=e2.id, code="IF-PY-REVOKED1", revoked=True))
    db.flush()
    return {"s": s, "tasks": tasks}


def turn_on(client, auth_header, user, handle="priya-dev", **extra):
    return client.put("/api/me/portfolio", headers=auth_header(user),
                      json={"public": True, "handle": handle, "headline": "Python learner", **extra})


def test_off_by_default_then_public(client, auth_header, world):
    s = world["s"]
    assert client.get("/api/me/portfolio", headers=auth_header(s)).json() == {"public": False, "handle": None, "headline": ""}
    assert client.get("/api/public/portfolio/priya-dev").status_code == 404
    assert turn_on(client, auth_header, s).json()["public"] is True
    body = client.get("/api/public/portfolio/Priya-Dev").json()
    assert body["name"] == "Priya Deshmukh" and body["headline"] == "Python learner"
    assert [(p["week"], p["url"], p["score"], p["viva"]) for p in body["projects"]] == [(1, "https://github.com/p/game", 9, "code")]
    assert [c["code"] for c in body["certificates"]] == ["IF-PY-PORTF0L1"]
    text = str(body)
    for private in ("priya@x.com", "2000-05-01", "Private mentor note", "wip", "old"):
        assert private not in text


def test_turning_off_hides_it(client, auth_header, world):
    turn_on(client, auth_header, world["s"])
    client.put("/api/me/portfolio", headers=auth_header(world["s"]), json={"public": False})
    assert client.get("/api/public/portfolio/priya-dev").status_code == 404
    assert client.get("/api/me/portfolio", headers=auth_header(world["s"])).json()["handle"] == "priya-dev"


def test_inactive_account_is_hidden(client, auth_header, world, db):
    turn_on(client, auth_header, world["s"])
    world["s"].is_active = False
    db.flush()
    assert client.get("/api/public/portfolio/priya-dev").status_code == 404


@pytest.mark.parametrize("handle", ["ab", "Has Space", "-dash", "dash-", "a--b", "admin", "x" * 31, "priya_dev"])
def test_bad_handles(client, auth_header, world, handle):
    assert turn_on(client, auth_header, world["s"], handle=handle).status_code == 422


def test_handle_needed_to_go_public(client, auth_header, world):
    r = client.put("/api/me/portfolio", headers=auth_header(world["s"]), json={"public": True})
    assert r.status_code == 422


def test_handle_taken(client, auth_header, world, make_user):
    turn_on(client, auth_header, world["s"])
    assert turn_on(client, auth_header, make_user("o@x.com"), handle="priya-dev").status_code == 409


def test_headline_limit_and_spaces(client, auth_header, world):
    assert turn_on(client, auth_header, world["s"], headline="x" * 141).status_code == 422
    assert turn_on(client, auth_header, world["s"], headline="  Python   and  SQL ").json()["headline"] == "Python and SQL"


def test_minors_show_first_name_only(world):
    s = world["s"]
    s.dob = date(2011, 1, 1)
    assert public_name(s, date(2026, 12, 3)) == "Priya"
    s.dob = date(2008, 12, 3)
    assert public_name(s, date(2026, 12, 3)) == "Priya Deshmukh"


def test_students_only(client, auth_header, make_user):
    m = make_user("m@x.com", "mentor")
    assert client.get("/api/me/portfolio", headers=auth_header(m)).status_code == 403
    assert client.put("/api/me/portfolio", headers=auth_header(m), json={"public": False}).status_code == 403
