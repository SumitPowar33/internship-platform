from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import Enrollment, LiveClass, Notification, Program, PushSubscription, Track
from app.services import push as P

FCM = "https://fcm.googleapis.com/fcm/send/abc123"
KEYS = {"p256dh": "B" * 87, "auth": "a" * 22}


@pytest.fixture
def world(db, make_user):
    from app.seed import run_seed

    run_seed(db, env="production")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    student, outsider = make_user("s@x.com"), make_user("o@x.com")
    db.add(Enrollment(user_id=student.id, program_id=program.id, status="active", start_date=date.today()))
    db.flush()
    return {"student": student, "outsider": outsider, "mentor": make_user("m@x.com", "mentor"),
            "mentor2": make_user("m2@x.com", "mentor"), "admin": make_user("a@x.com", "admin")}


def new_class(client, auth_header, user, starts=None, **kw):
    starts = starts or datetime.now(timezone.utc) + timedelta(days=1)
    body = {"track_slug": "python", "title": "Debugging live", "starts_at": starts.isoformat(),
            "minutes": 60, "join_url": "https://meet.google.com/abc-defg-hij", **kw}
    return client.post("/api/live-classes", headers=auth_header(user), json=body)


# ---------- live classes ----------

def test_schedule_and_link_only_when_open(client, auth_header, world, db):
    c = new_class(client, auth_header, world["mentor"]).json()
    assert c["state"] == "upcoming" and c["join_url"]  # host sees the link
    note = db.scalar(select(Notification).where(Notification.user_id == world["student"].id, Notification.kind == "live_class"))
    assert note and "IST" in note.body and note.link == "/live"
    seen = client.get("/api/live-classes", headers=auth_header(world["student"])).json()
    assert seen[0]["title"] == "Debugging live" and seen[0]["join_url"] is None
    row = db.get(LiveClass, c["id"])
    row.starts_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.flush()
    assert client.get("/api/live-classes", headers=auth_header(world["student"])).json()[0]["state"] == "open"
    assert client.get("/api/live-classes", headers=auth_header(world["student"])).json()[0]["join_url"]
    row.starts_at = datetime.now(timezone.utc) - timedelta(hours=2)
    db.flush()
    s = client.get("/api/live-classes", headers=auth_header(world["student"])).json()[0]
    assert s["state"] == "ended" and s["join_url"] is None


def test_outsiders_see_nothing(client, auth_header, world):
    new_class(client, auth_header, world["mentor"])
    assert client.get("/api/live-classes", headers=auth_header(world["outsider"])).json() == []


@pytest.mark.parametrize("url", ["http://meet.google.com/x", "https://evil.com/meet", "https://meet.google.com.evil.com/x",
                                 "https://user:pw@zoom.us/j/1", "javascript:alert(1)"])
def test_only_real_meeting_links(client, auth_header, world, url):
    assert new_class(client, auth_header, world["mentor"], join_url=url).status_code == 422


@pytest.mark.parametrize("url", ["https://us02web.zoom.us/j/123", "https://meet.jit.si/InternForgePython", "https://teams.microsoft.com/l/x"])
def test_meeting_hosts_allowed(client, auth_header, world, url):
    assert new_class(client, auth_header, world["mentor"], join_url=url).status_code == 201


def test_past_or_naive_times_rejected(client, auth_header, world):
    assert new_class(client, auth_header, world["mentor"], starts=datetime.now(timezone.utc) - timedelta(hours=1)).status_code == 422
    body = {"track_slug": "python", "title": "x" * 5, "starts_at": "2030-01-01T10:00:00", "join_url": "https://meet.jit.si/a"}
    assert client.post("/api/live-classes", headers=auth_header(world["mentor"]), json=body).status_code == 422


def test_cancel_rules(client, auth_header, world):
    c = new_class(client, auth_header, world["mentor"]).json()
    assert client.post(f"/api/live-classes/{c['id']}/cancel", headers=auth_header(world["mentor2"])).status_code == 403
    assert client.post(f"/api/live-classes/{c['id']}/cancel", headers=auth_header(world["student"])).status_code == 403
    assert client.post(f"/api/live-classes/{c['id']}/cancel", headers=auth_header(world["admin"])).json()["state"] == "cancelled"
    assert client.post("/api/live-classes/9999/cancel", headers=auth_header(world["admin"])).status_code == 404
    assert new_class(client, auth_header, world["student"]).status_code == 403


# ---------- push ----------

@pytest.fixture
def vapid(monkeypatch):
    pub, priv = P.generate_keys()
    monkeypatch.setenv("VAPID_PUBLIC_KEY", pub)
    monkeypatch.setenv("VAPID_PRIVATE_KEY", priv)
    get_settings.cache_clear()
    yield pub
    get_settings.cache_clear()


def test_push_off_without_keys(client, auth_header, world):
    assert client.get("/api/push/config", headers=auth_header(world["student"])).json() == {"enabled": False, "public_key": None}
    r = client.post("/api/push/subscribe", headers=auth_header(world["student"]), json={"endpoint": FCM, "keys": KEYS})
    assert r.status_code == 409


def test_subscribe_and_unsubscribe(client, auth_header, world, db, vapid):
    s = world["student"]
    assert client.get("/api/push/config", headers=auth_header(s)).json()["public_key"] == vapid
    assert client.post("/api/push/subscribe", headers=auth_header(s), json={"endpoint": FCM, "keys": KEYS}).status_code == 204
    assert client.post("/api/push/subscribe", headers=auth_header(world["outsider"]), json={"endpoint": FCM, "keys": KEYS}).status_code == 204
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == FCM))
    assert sub.user_id == world["outsider"].id  # shared phone moves to the new account
    client.post("/api/push/unsubscribe", headers=auth_header(s), json={"endpoint": FCM})
    assert db.scalar(select(PushSubscription.id)) is not None  # not s's any more, so not removed
    client.post("/api/push/unsubscribe", headers=auth_header(world["outsider"]), json={"endpoint": FCM})
    assert db.scalar(select(PushSubscription.id)) is None


@pytest.mark.parametrize("endpoint", ["https://evil.com/push", "http://fcm.googleapis.com/x", "https://localhost/x",
                                      "https://fcm.googleapis.com:8443/x", "https://10.0.0.1/x"])
def test_subscribe_rejects_non_push_addresses(client, auth_header, world, vapid, endpoint):
    r = client.post("/api/push/subscribe", headers=auth_header(world["student"]), json={"endpoint": endpoint, "keys": KEYS})
    assert r.status_code == 422


def test_allowed_endpoints():
    assert P.allowed_endpoint("https://web.push.apple.com/abc")
    assert P.allowed_endpoint("https://wns2-db5p.notify.windows.com/w/?token=x")
    assert P.allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/x")
    assert not P.allowed_endpoint("https://notify.windows.com.evil.com/x")


def test_device_limit(client, auth_header, world, db, vapid):
    for i in range(7):
        client.post("/api/push/subscribe", headers=auth_header(world["student"]),
                    json={"endpoint": f"{FCM}{i}", "keys": KEYS})
    eps = set(db.scalars(select(PushSubscription.endpoint)))
    assert len(eps) == 5 and f"{FCM}6" in eps and f"{FCM}0" not in eps


def test_notification_pushes_after_commit_only_once(client, auth_header, world, db, vapid, monkeypatch):
    sent = []
    monkeypatch.setattr(P, "_pool", type("Now", (), {"submit": staticmethod(lambda fn, *a: sent.append(a))})())
    client.post("/api/push/subscribe", headers=auth_header(world["student"]), json={"endpoint": FCM, "keys": KEYS})
    new_class(client, auth_header, world["mentor"])
    assert len(sent) == 1
    subs, payload = sent[0]
    assert subs[0][1] == FCM and '"link": "/live"' in payload


def test_send_removes_gone_subscriptions(db, world, vapid, monkeypatch):
    import pywebpush

    db.add(PushSubscription(user_id=world["student"].id, endpoint=FCM, p256dh=KEYS["p256dh"], auth=KEYS["auth"]))
    db.commit()
    sid = db.scalar(select(PushSubscription.id))

    class Gone:
        status_code = 410

    def fake(*a, **k):
        raise pywebpush.WebPushException("gone", response=Gone())

    monkeypatch.setattr(pywebpush, "webpush", fake)

    class Same:  # use the test's own session (it runs inside a rolled-back transaction)
        def __enter__(self):
            return db

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(P, "SessionLocal", Same)
    P._send([(sid, FCM, "k", "a")], "{}")
    db.expire_all()
    assert db.get(PushSubscription, sid) is None
