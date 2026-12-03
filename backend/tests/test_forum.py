from datetime import date

import pytest
from sqlalchemy import select

from app.models import Enrollment, ForumAnswer, Notification, Program, Track
from app.routers import forum as F
from app.routers.forum import display_name


@pytest.fixture
def world(db, make_user):
    from app.seed import run_seed

    run_seed(db, env="production")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    users = {}
    for email in ("priya@x.com", "rahul@x.com"):
        u = make_user(email)
        users[email.split("@")[0]] = u
        db.add(Enrollment(user_id=u.id, program_id=program.id, status="active", start_date=date.today()))
    users["priya"].name = "Priya Deshmukh"
    users["outsider"] = make_user("out@x.com")
    users["mentor"] = make_user("m@x.com", "mentor")
    db.flush()
    return users


def ask(client, auth_header, user, title="How do I read a CSV file?", body="My code fails on the header row.", **kw):
    return client.post("/api/forum/questions", headers=auth_header(user),
                       json={"track_slug": "python", "title": title, "body": body, **kw})


def reply(client, auth_header, user, qid, body="Use csv.DictReader, it reads the header for you."):
    return client.post(f"/api/forum/questions/{qid}/answers", headers=auth_header(user), json={"body": body})


def test_ask_answer_vote_accept(client, auth_header, world, db):
    priya, rahul, mentor = world["priya"], world["rahul"], world["mentor"]
    q = ask(client, auth_header, priya, week_no=2).json()
    assert q["author"] == {"name": "Priya D.", "role": "student", "is_me": True} and q["week_no"] == 2
    a1 = reply(client, auth_header, rahul, q["id"]).json()["answer_list"][0]
    a2 = reply(client, auth_header, mentor, q["id"], "Skip the first row with next(reader).").json()["answer_list"][1]
    assert db.scalar(select(Notification).where(Notification.user_id == priya.id, Notification.kind == "forum_answer"))

    assert client.put(f"/api/forum/answers/{a2['id']}/vote", headers=auth_header(priya)).status_code == 204
    assert client.put(f"/api/forum/answers/{a2['id']}/vote", headers=auth_header(priya)).status_code == 204  # idempotent
    assert client.put(f"/api/forum/questions/{q['id']}/vote", headers=auth_header(rahul)).status_code == 204
    assert client.put(f"/api/forum/questions/{q['id']}/vote", headers=auth_header(priya)).status_code == 409  # own

    detail = client.get(f"/api/forum/questions/{q['id']}", headers=auth_header(rahul)).json()
    assert detail["votes"] == 1 and detail["my_vote"] and detail["can_accept"] is False
    assert [a["votes"] for a in detail["answer_list"]] == [1, 0]  # most votes first

    assert client.post(f"/api/forum/questions/{q['id']}/accept", headers=auth_header(rahul),
                       json={"answer_id": a1["id"]}).status_code == 403
    done = client.post(f"/api/forum/questions/{q['id']}/accept", headers=auth_header(priya), json={"answer_id": a1["id"]}).json()
    assert done["answered"] and done["answer_list"][0]["id"] == a1["id"] and done["answer_list"][0]["accepted"]

    client.delete(f"/api/forum/answers/{a2['id']}/vote", headers=auth_header(priya))
    detail = client.get(f"/api/forum/questions/{q['id']}", headers=auth_header(priya)).json()
    assert next(a for a in detail["answer_list"] if a["id"] == a2["id"])["votes"] == 0


def test_list_sort_search_and_unanswered(client, auth_header, world):
    priya, rahul = world["priya"], world["rahul"]
    q1 = ask(client, auth_header, priya, "Loops versus comprehensions?").json()
    q2 = ask(client, auth_header, priya, "Why does my CSV parse fail?").json()
    client.put(f"/api/forum/questions/{q1['id']}/vote", headers=auth_header(rahul))
    a = reply(client, auth_header, rahul, q2["id"]).json()["answer_list"][0]
    client.post(f"/api/forum/questions/{q2['id']}/accept", headers=auth_header(priya), json={"answer_id": a["id"]})

    def ids(**params):
        r = client.get("/api/forum/questions", headers=auth_header(rahul), params={"track_slug": "python", **params})
        return [x["id"] for x in r.json()]

    assert ids() == [q2["id"], q1["id"]]
    assert ids(sort="top")[0] == q1["id"]
    assert ids(sort="unanswered") == [q1["id"]]
    assert ids(q="csv") == [q2["id"]]
    assert ids(q="100%_") == []


def test_only_enrolled_students_and_staff(client, auth_header, world):
    q = ask(client, auth_header, world["priya"]).json()
    out = world["outsider"]
    assert client.get("/api/forum/questions?track_slug=python", headers=auth_header(out)).status_code == 404
    assert ask(client, auth_header, out).status_code == 404
    assert client.get(f"/api/forum/questions/{q['id']}", headers=auth_header(out)).status_code == 404
    assert reply(client, auth_header, out, q["id"]).status_code == 404
    assert client.put(f"/api/forum/questions/{q['id']}/vote", headers=auth_header(out)).status_code == 404
    assert client.get("/api/forum/questions?track_slug=python", headers=auth_header(world["mentor"])).status_code == 200
    assert client.get("/api/forum/questions?track_slug=nope", headers=auth_header(world["mentor"])).status_code == 404


def test_staff_hide_posts(client, auth_header, world):
    priya, rahul, mentor = world["priya"], world["rahul"], world["mentor"]
    q = ask(client, auth_header, priya).json()
    a = reply(client, auth_header, rahul, q["id"], "Spam spam spam link").json()["answer_list"][0]
    client.post(f"/api/forum/questions/{q['id']}/accept", headers=auth_header(priya), json={"answer_id": a["id"]})
    assert client.post(f"/api/forum/answers/{a['id']}/hide", headers=auth_header(rahul)).status_code == 403
    assert client.post(f"/api/forum/answers/{a['id']}/hide", headers=auth_header(mentor)).status_code == 204
    seen = client.get(f"/api/forum/questions/{q['id']}", headers=auth_header(priya)).json()
    assert seen["answer_list"] == [] and seen["answered"] is False
    assert len(client.get(f"/api/forum/questions/{q['id']}", headers=auth_header(mentor)).json()["answer_list"]) == 1
    assert client.put(f"/api/forum/answers/{a['id']}/vote", headers=auth_header(priya)).status_code == 404
    client.post(f"/api/forum/questions/{q['id']}/hide", headers=auth_header(mentor))
    assert client.get(f"/api/forum/questions/{q['id']}", headers=auth_header(rahul)).status_code == 404
    assert client.get("/api/forum/questions?track_slug=python", headers=auth_header(rahul)).json() == []


def test_accept_rules(client, auth_header, world, db):
    priya, mentor = world["priya"], world["mentor"]
    q = ask(client, auth_header, priya).json()
    other = ask(client, auth_header, priya, "Another question here").json()
    a = reply(client, auth_header, mentor, other["id"]).json()["answer_list"][0]
    r = client.post(f"/api/forum/questions/{q['id']}/accept", headers=auth_header(priya), json={"answer_id": a["id"]})
    assert r.status_code == 404  # answer from another question
    assert client.post(f"/api/forum/questions/{other['id']}/accept", headers=auth_header(mentor),
                       json={"answer_id": a["id"]}).json()["answered"]
    assert client.post(f"/api/forum/questions/{other['id']}/accept", headers=auth_header(priya),
                       json={"answer_id": None}).json()["answered"] is False


@pytest.mark.parametrize("title,body", [("short", "long enough body"), ("Long enough title", "tiny"), ("x" * 151, "body is fine")])
def test_validation(client, auth_header, world, title, body):
    assert ask(client, auth_header, world["priya"], title, body).status_code == 422


def test_daily_limit(client, auth_header, world, monkeypatch):
    monkeypatch.setattr(F, "POSTS_PER_DAY", 2)
    q = ask(client, auth_header, world["priya"]).json()
    assert reply(client, auth_header, world["priya"], q["id"]).status_code == 201
    assert reply(client, auth_header, world["priya"], q["id"]).status_code == 429
    assert ask(client, auth_header, world["rahul"]).status_code == 201


def test_display_names(make_user, db):
    u = make_user("a@x.com")
    u.name = "Aarav"
    assert display_name(u) == "Aarav"
    u.name = "Aarav Kumar Shah"
    assert display_name(u) == "Aarav S."
    m = make_user("m@x.com", "mentor")
    m.name = "Rohit Kulkarni"
    assert display_name(m) == "Rohit Kulkarni"
    assert db.scalar(select(ForumAnswer)) is None
