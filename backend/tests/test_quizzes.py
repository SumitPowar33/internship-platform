import asyncio
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import inspect, select

import app.routers.quizzes as qz
from app.config import get_settings
from app.models import Quiz, QuizAttempt, QuizQuestion


@pytest.fixture
def quiz(db):
    now = datetime.now(timezone.utc)
    q = Quiz(title="Launch quiz", description="d", prize_text="Prize to be announced",
             starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1), is_published=True)
    db.add(q)
    db.flush()
    db.add_all([QuizQuestion(quiz_id=q.id, text=f"Q{i}", options=["a", "b", "c", "d"], correct_index=i % 4)
                for i in range(4)])
    db.flush()
    return q


RIGHT = [0, 1, 2, 3]


def start(client, h, quiz_id):
    return client.post(f"/api/quizzes/{quiz_id}/start", headers=h)


def play(client, h, quiz_id, answers=RIGHT, token=None):
    token = token or start(client, h, quiz_id).json()["start_token"]
    return client.post(f"/api/quizzes/{quiz_id}/submit", headers=h, json={"start_token": token, "answers": answers})


# ---------- listing ----------

def test_list_is_public_free_and_shows_state(client, quiz, db):
    now = datetime.now(timezone.utc)
    db.add(Quiz(title="Hidden", starts_at=now, ends_at=now + timedelta(hours=1), is_published=False))
    db.add(Quiz(title="Soon", starts_at=now + timedelta(days=1), ends_at=now + timedelta(days=2), is_published=True))
    db.flush()
    rows = {q["title"]: q for q in client.get("/api/quizzes").json()}
    assert set(rows) == {"Launch quiz", "Soon"}
    assert rows["Launch quiz"]["state"] == "open" and rows["Soon"]["state"] == "upcoming"
    assert rows["Launch quiz"]["entry"] == "free" and rows["Launch quiz"]["question_count"] == 4


def test_no_fee_anywhere_in_quiz_api(client, quiz, make_user, auth_header):
    def keys(obj):
        if isinstance(obj, dict):
            return set(obj) | set().union(*(keys(v) for v in obj.values()))
        if isinstance(obj, list):
            return set().union(*(keys(v) for v in obj)) if obj else set()
        return set()

    found = keys(client.get("/api/quizzes").json()) | keys(start(client, auth_header(make_user()), quiz.id).json())
    assert not {k for k in found if "price" in k or "fee" in k}


def test_quizzes_table_has_no_fee_column(migrated_engine):
    assert not {"price", "fee", "entry_fee"} & {c["name"] for c in inspect(migrated_engine).get_columns("quizzes")}


# ---------- start ----------

def test_start_needs_login_and_hides_answers(client, quiz, make_user, auth_header):
    assert start(client, {}, quiz.id).status_code == 401
    r = start(client, auth_header(make_user()), quiz.id)
    assert r.status_code == 200 and len(r.json()["questions"]) == 4
    assert "correct" not in r.text


def test_cannot_start_unpublished_closed_or_upcoming(client, quiz, db, make_user, auth_header):
    h = auth_header(make_user())
    quiz.is_published = False
    db.flush()
    assert start(client, h, quiz.id).status_code == 404
    quiz.is_published = True
    quiz.ends_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    quiz.starts_at = quiz.ends_at - timedelta(hours=1)
    db.flush()
    assert start(client, h, quiz.id).status_code == 409
    assert start(client, h, 999999).status_code == 404


# ---------- submit ----------

def test_full_score_and_rank(client, quiz, make_user, auth_header):
    r = play(client, auth_header(make_user()), quiz.id)
    assert r.status_code == 200
    body = r.json()
    assert (body["score"], body["total"], body["rank"]) == (4, 4, 1) and body["time_taken_ms"] >= 0


def test_one_attempt_per_user(client, quiz, make_user, auth_header):
    h = auth_header(make_user())
    token = start(client, h, quiz.id).json()["start_token"]
    assert play(client, h, quiz.id, token=token).status_code == 200
    assert start(client, h, quiz.id).status_code == 409
    assert play(client, h, quiz.id, token=token).status_code == 409  # replaying the old token


def test_server_measures_time(client, quiz, make_user, auth_header):
    user = make_user()
    started = datetime.now(timezone.utc) - timedelta(seconds=90)
    token = qz._start_token(quiz.id, user.id, started)
    body = play(client, auth_header(user), quiz.id, token=token).json()
    assert 89_000 <= body["time_taken_ms"] <= 120_000


@pytest.mark.parametrize("bad", ["not-a-token", "wrong-quiz", "wrong-user", "wrong-type", "expired"])
def test_bad_start_tokens(client, quiz, make_user, auth_header, bad):
    user, other = make_user("u@x.com"), make_user("o@x.com")
    now = datetime.now(timezone.utc)
    secret = get_settings().jwt_secret
    tokens = {
        "not-a-token": "not-a-token",
        "wrong-quiz": qz._start_token(quiz.id + 1, user.id, now),
        "wrong-user": qz._start_token(quiz.id, other.id, now),
        "wrong-type": jwt.encode({"typ": "x", "quiz": quiz.id, "sub": str(user.id), "iat": now,
                                  "exp": now + timedelta(minutes=5)}, secret, algorithm="HS256"),
        "expired": qz._start_token(quiz.id, user.id, now - timedelta(minutes=qz.MAX_QUIZ_MINUTES + 1)),
    }
    assert play(client, auth_header(user), quiz.id, token=tokens[bad]).status_code == 409


def test_submit_after_close_rejected(client, quiz, db, make_user, auth_header):
    user = make_user()
    token = start(client, auth_header(user), quiz.id).json()["start_token"]
    quiz.ends_at = datetime.now(timezone.utc) - timedelta(minutes=3)
    db.flush()
    assert play(client, auth_header(user), quiz.id, token=token).status_code == 409


@pytest.mark.parametrize("answers", [[0, 1, 2], [0, 1, 2, 3, 0], [4, 0, 0, 0]])
def test_bad_answers(client, quiz, make_user, auth_header, answers):
    assert play(client, auth_header(make_user()), quiz.id, answers=answers).status_code == 422


def test_result_never_returns_correct_answers(client, quiz, make_user, auth_header):
    r = play(client, auth_header(make_user()), quiz.id, answers=[None] * 4)
    assert set(r.json()) == {"score", "total", "time_taken_ms", "rank"}


# ---------- leaderboard ----------

def test_leaderboard_orders_by_score_then_time_and_hides_full_names(client, quiz, db, make_user):
    people = [("Priya Deshmukh", 4, 60_000), ("Ravi Kumar", 4, 45_000), ("Anu", 2, 10_000)]
    for name, score, ms in people:
        u = make_user(f"{name.split()[0].lower()}@x.com")
        u.name = name
        db.add(QuizAttempt(quiz_id=quiz.id, user_id=u.id, answers=[0] * 4, score=score, time_taken_ms=ms))
    db.flush()
    rows = client.get(f"/api/quizzes/{quiz.id}/leaderboard").json()
    assert [(r["rank"], r["name"], r["score"]) for r in rows] == [(1, "Ravi K.", 4), (2, "Priya D.", 4), (3, "Anu", 2)]
    assert "Deshmukh" not in str(rows) and "@" not in str(rows)


def test_rank_returned_on_submit_matches_leaderboard(client, quiz, db, make_user, auth_header):
    fast = make_user("fast@x.com")
    db.add(QuizAttempt(quiz_id=quiz.id, user_id=fast.id, answers=RIGHT, score=4, time_taken_ms=1))
    db.flush()
    assert play(client, auth_header(make_user()), quiz.id).json()["rank"] == 2


def test_display_names():
    assert qz.display_name("Priya Deshmukh") == "Priya D."
    assert qz.display_name("Anu") == "Anu" and qz.display_name("  ") == "Student"


def test_leaderboard_unknown_quiz(client):
    assert client.get("/api/quizzes/999999/leaderboard").status_code == 404
    assert client.get("/api/quizzes/999999/leaderboard/stream").status_code == 404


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


def test_stream_sends_only_when_leaderboard_changes(monkeypatch):
    monkeypatch.setattr(qz, "POLL_SECONDS", 0)
    monkeypatch.setattr(qz, "HEARTBEAT_SECONDS", 10_000)
    snapshots = iter([((0, 0), []), ((0, 0), []), ((1, 7), [{"rank": 1, "name": "Ravi K."}])])

    def snap(_):
        return next(snapshots)

    events = collect(qz.leaderboard_events(1, FakeRequest(), snap), 2)
    assert events[0] == "event: leaderboard\ndata: []\n\n"
    assert "Ravi K." in events[1]


def test_stream_heartbeat_and_disconnect(monkeypatch):
    monkeypatch.setattr(qz, "POLL_SECONDS", 0)
    monkeypatch.setattr(qz, "HEARTBEAT_SECONDS", 0)
    events = collect(qz.leaderboard_events(1, FakeRequest(disconnect_after=3), lambda _: ((0, 0), [])), 10)
    assert events[0].startswith("event: leaderboard") and ": keep-alive\n\n" in events
    assert len(events) == 3  # stopped when the browser went away


def test_stream_ends_after_max_lifetime(monkeypatch):
    monkeypatch.setattr(qz, "POLL_SECONDS", 0)
    monkeypatch.setattr(qz, "STREAM_MAX_SECONDS", 0)
    assert collect(qz.leaderboard_events(1, FakeRequest(), lambda _: ((0, 0), [])), 5) == []


def test_stream_endpoint(client, quiz, monkeypatch):
    monkeypatch.setattr(qz, "POLL_SECONDS", 0)
    monkeypatch.setattr(qz, "STREAM_MAX_SECONDS", 0.05)
    monkeypatch.setattr(qz, "_snapshot", lambda _: ((1, 1), [{"rank": 1, "name": "Ravi K.", "score": 4,
                                                             "time_taken_ms": 5}]))
    with client.stream("GET", f"/api/quizzes/{quiz.id}/leaderboard/stream") as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    assert "event: leaderboard" in body and "Ravi K." in body


def test_real_snapshot_reads_committed_attempts(migrated_engine):
    from sqlalchemy.orm import Session

    from app.models import User

    with Session(migrated_engine) as s:
        now = datetime.now(timezone.utc)
        quiz = Quiz(title="Snap", starts_at=now, ends_at=now + timedelta(hours=1), is_published=True)
        user = User(name="Snap Tester", email="snap@x.com", password_hash="x")
        s.add_all([quiz, user])
        s.flush()
        s.add(QuizAttempt(quiz_id=quiz.id, user_id=user.id, answers=[0], score=1, time_taken_ms=10))
        s.commit()
        try:
            version, rows = qz._snapshot(quiz.id)
            assert version[0] == 1 and rows[0]["name"] == "Snap T."
        finally:
            s.delete(s.get(QuizAttempt, s.scalar(select(QuizAttempt.id).where(QuizAttempt.quiz_id == quiz.id))))
            s.delete(quiz)
            s.delete(user)
            s.commit()
