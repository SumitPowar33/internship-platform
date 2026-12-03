import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.routers.notifications as nt
from app.models import Notification, Program, Task, Track, User
from app.seed import run_seed
from app.services.notify import notify


@pytest.fixture
def world(db, client, make_user, auth_header):
    run_seed(db, env="production")
    student, other = make_user("s@x.com"), make_user("o@x.com")
    mentor, admin = make_user("m@x.com", "mentor"), make_user("a@x.com", "admin")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    eid = client.post("/api/enrollments", headers=auth_header(student), json={"program_id": program.id}).json()[
        "enrollment"]["id"]
    return {"student": student, "other": other, "mentor": mentor, "admin": admin, "eid": eid, "program": program}


def items(client, auth_header, who, **params):
    return client.get("/api/notifications", headers=auth_header(who), params=params).json()


def activate(client, auth_header, world, **body):
    client.post(f"/api/admin/enrollments/{world['eid']}/activate", headers=auth_header(world["admin"]), json=body)


def test_activation_notifies_student_only(client, auth_header, world):
    activate(client, auth_header, world)
    body = items(client, auth_header, world["student"])
    assert body["unread_count"] == 1 and body["items"][0]["kind"] == "program_started"
    assert items(client, auth_header, world["other"])["items"] == []


def test_review_notifications_and_certificate_ready(client, auth_header, world, db):
    activate(client, auth_header, world, unlock_all=True)
    client.post(f"/api/admin/enrollments/{world['eid']}/assign-mentor", headers=auth_header(world["admin"]),
                json={"mentor_id": world["mentor"].id})
    tasks = db.scalars(select(Task).where(Task.program_id == world["program"].id).order_by(Task.week_no)).all()
    fb = "Good work overall, add tests next time."
    sid = client.post(f"/api/tasks/{tasks[0].id}/submissions", headers=auth_header(world["student"]),
                      json={"url": "https://github.com/s/p"}).json()["id"]
    client.post(f"/api/mentor/submissions/{sid}/review", headers=auth_header(world["mentor"]),
                json={"score": 5, "feedback": fb, "decision": "changes_requested"})
    assert items(client, auth_header, world["student"])["items"][0]["kind"] == "changes_requested"
    for t in tasks:
        sid = client.post(f"/api/tasks/{t.id}/submissions", headers=auth_header(world["student"]),
                          json={"url": "https://github.com/s/p2"}).json()["id"]
        client.post(f"/api/mentor/submissions/{sid}/review", headers=auth_header(world["mentor"]),
                    json={"score": 9, "feedback": fb, "decision": "approved"})
    kinds = [n["kind"] for n in items(client, auth_header, world["student"], limit=100)["items"]]
    assert kinds[0] == "certificate_ready" and kinds.count("feedback_received") == len(tasks)
    assert kinds.count("certificate_ready") == 1


def test_week_unlock_notice_created_once(client, auth_header, world, db):
    activate(client, auth_header, world, start_date=(date.today() - timedelta(days=8)).isoformat())
    for _ in range(3):
        body = items(client, auth_header, world["student"])
    kinds = [n["kind"] for n in body["items"]]
    assert kinds.count("week_unlocked") == 1 and body["items"][0]["title"] == "Week 2 is open"


def test_quiz_publish_announces_to_students_once(client, auth_header, world):
    now = datetime.now(timezone.utc)
    quiz = {"title": "Friday quiz", "starts_at": now.isoformat(), "ends_at": (now + timedelta(hours=2)).isoformat(),
            "questions": [{"text": "Which tag makes a link?", "options": ["<a>", "<p>", "<b>", "<i>"],
                           "correct_index": 0}]}
    qid = client.post("/api/admin/quizzes", headers=auth_header(world["admin"]), json=quiz).json()["id"]
    assert items(client, auth_header, world["student"])["items"] == []
    for _ in range(2):
        client.patch(f"/api/admin/quizzes/{qid}", headers=auth_header(world["admin"]), json={"is_published": True})
    for who in (world["student"], world["other"]):
        assert [n["kind"] for n in items(client, auth_header, who)["items"]] == ["quiz_published"]
    assert items(client, auth_header, world["mentor"])["items"] == []


def test_mark_read_and_read_all(client, auth_header, world, db):
    for i in range(3):
        notify(db, world["student"].id, "quiz_published", f"Quiz {i}")
    db.flush()
    first = items(client, auth_header, world["student"])["items"][0]["id"]
    assert client.post(f"/api/notifications/{first}/read", headers=auth_header(world["student"])).status_code == 204
    assert items(client, auth_header, world["student"])["unread_count"] == 2
    assert len(items(client, auth_header, world["student"], unread_only=True)["items"]) == 2
    client.post("/api/notifications/read-all", headers=auth_header(world["student"]))
    assert items(client, auth_header, world["student"])["unread_count"] == 0


def test_cannot_read_someone_elses(client, auth_header, world, db):
    notify(db, world["student"].id, "quiz_published", "Mine")
    db.flush()
    nid = db.scalar(select(Notification.id).where(Notification.user_id == world["student"].id))
    assert client.post(f"/api/notifications/{nid}/read", headers=auth_header(world["other"])).status_code == 404
    assert db.get(Notification, nid).is_read is False
    client.post("/api/notifications/read-all", headers=auth_header(world["other"]))
    assert db.get(Notification, nid).is_read is False


def test_needs_login(client):
    assert client.get("/api/notifications").status_code == 401
    assert client.get("/api/notifications/stream").status_code == 401


# ---------- live stream ----------

class FakeRequest:
    def __init__(self, disconnect_after=None):
        self.calls, self.disconnect_after = 0, disconnect_after

    async def is_disconnected(self):
        self.calls += 1
        return self.disconnect_after is not None and self.calls > self.disconnect_after


def collect(gen, n):
    async def run():
        out = []
        async for ev in gen:
            out.append(ev)
            if len(out) >= n:
                break
        return out

    return asyncio.run(run())


def test_stream_pushes_only_new_items(monkeypatch):
    monkeypatch.setattr(nt, "POLL_SECONDS", 0)
    monkeypatch.setattr(nt, "HEARTBEAT_SECONDS", 10_000)
    calls = []
    replies = iter([(2, 5, [{"id": 4}, {"id": 5}]), (2, 5, []), (3, 6, [{"id": 6, "title": "New"}])])

    def snap(uid, after):
        calls.append((uid, after))
        return next(replies)

    events = collect(nt.notification_events(7, FakeRequest(), snap), 2)
    assert '"unread_count": 2' in events[0] and '"new": []' in events[0]  # old items are not re-sent
    assert '"id": 6' in events[1]
    assert calls[1] == (7, 5) and all(uid == 7 for uid, _ in calls)


def test_stream_heartbeat_disconnect_and_lifetime(monkeypatch):
    monkeypatch.setattr(nt, "POLL_SECONDS", 0)
    monkeypatch.setattr(nt, "HEARTBEAT_SECONDS", 0)
    events = collect(nt.notification_events(1, FakeRequest(disconnect_after=3), lambda u, a: (0, 0, [])), 10)
    assert events[0].startswith("event: notifications") and ": keep-alive\n\n" in events and len(events) == 3
    monkeypatch.setattr(nt, "STREAM_MAX_SECONDS", 0)
    assert collect(nt.notification_events(1, FakeRequest(), lambda u, a: (0, 0, [])), 3) == []


def test_stream_endpoint_uses_callers_identity(client, auth_header, world, monkeypatch):
    seen = []
    monkeypatch.setattr(nt, "POLL_SECONDS", 0)
    monkeypatch.setattr(nt, "STREAM_MAX_SECONDS", 0.05)
    monkeypatch.setattr(nt, "_snapshot", lambda uid, after: (seen.append(uid), (1, 1, []))[1])
    with client.stream("GET", "/api/notifications/stream", headers=auth_header(world["student"])) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    assert "event: notifications" in body and set(seen) == {world["student"].id}


def test_real_snapshot_only_reads_own_notifications(migrated_engine):
    from sqlalchemy.orm import Session

    with Session(migrated_engine) as s:
        a = User(name="Snap A", email="snap-a@x.com", password_hash="x")
        b = User(name="Snap B", email="snap-b@x.com", password_hash="x")
        s.add_all([a, b])
        s.flush()
        s.add_all([Notification(user_id=a.id, kind="quiz_published", title="for A"),
                   Notification(user_id=b.id, kind="quiz_published", title="for B")])
        s.commit()
        try:
            unread, newest, rows = nt._snapshot(a.id, 0)
            assert unread == 1 and [r["title"] for r in rows] == ["for A"]
        finally:
            s.delete(a)
            s.delete(b)
            s.commit()

