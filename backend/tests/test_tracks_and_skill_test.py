from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import TestAttempt, TestQuestion, Track
from app.seed import run_seed
from app.services.skill_test import QUESTIONS_PER_TEST, level_for, percent_of, placement_message, score_answers


@pytest.fixture
def seeded(db):
    run_seed(db, env="production")  # content only, no demo users
    return db


def correct_answers(db, attempt_id):
    attempt = db.get(TestAttempt, attempt_id)
    by_id = {q.id: q for q in db.scalars(select(TestQuestion).where(TestQuestion.id.in_(attempt.question_ids)))}
    return [by_id[i].correct_index for i in attempt.question_ids]


def wrong(answer):
    return (answer + 1) % 4


# ---------- pure scoring ----------

@pytest.mark.parametrize(
    "percent,level",
    [(0, "beginner"), (39, "beginner"), (40, "intermediate"), (74, "intermediate"), (75, "advanced"), (100, "advanced")],
)
def test_level_boundaries(percent, level):
    assert level_for(percent) == level


def test_scoring_helpers():
    assert score_answers([0, 1, None, 3], [0, 2, 1, 3]) == 2
    assert percent_of(7, 10) == 70 and percent_of(0, 0) == 0
    assert "not a selection" in placement_message("beginner")


# ---------- tracks ----------

def test_list_tracks_public_with_prices(client, seeded):
    r = client.get("/api/tracks")
    assert r.status_code == 200
    tracks = r.json()
    assert len(tracks) == 7
    assert all({(p["months"], p["price_inr"]) for p in t["programs"]} == {(3, 499), (6, 999)} for t in tracks)


def test_inactive_track_hidden(client, seeded):
    seeded.scalar(select(Track).where(Track.slug == "python")).is_active = False
    seeded.flush()
    assert "python" not in {t["slug"] for t in client.get("/api/tracks").json()}
    assert client.get("/api/tracks/python").status_code == 404
    assert client.post("/api/tests/python/start").status_code in (401, 404)


def test_track_detail_shows_24_week_curriculum(client, seeded):
    r = client.get("/api/tracks/devops-cloud")
    assert r.status_code == 200
    body = r.json()
    assert [w["week_no"] for w in body["curriculum"]] == list(range(1, 25))


def test_unknown_track_404(client, seeded):
    assert client.get("/api/tracks/astrology").status_code == 404


# ---------- skill test ----------

def test_start_requires_login(client, seeded):
    assert client.post("/api/tests/python/start").status_code == 401


def test_start_gives_10_questions_without_answers(client, seeded, make_user, auth_header):
    r = client.post("/api/tests/python/start", headers=auth_header(make_user()))
    assert r.status_code == 200
    body = r.json()
    assert len(body["questions"]) == QUESTIONS_PER_TEST
    assert len({q["id"] for q in body["questions"]}) == QUESTIONS_PER_TEST
    assert "correct" not in r.text  # never leak the answers
    assert body["time_limit_minutes"] == 30


def test_only_approved_questions_are_used(client, seeded, make_user, auth_header):
    track = seeded.scalar(select(Track).where(Track.slug == "python"))
    for q in seeded.scalars(select(TestQuestion).where(TestQuestion.track_id == track.id)):
        q.status = "draft"
    seeded.flush()
    r = client.post("/api/tests/python/start", headers=auth_header(make_user()))
    assert r.status_code == 409


def test_reload_returns_same_open_attempt(client, seeded, make_user, auth_header):
    h = auth_header(make_user())
    first = client.post("/api/tests/python/start", headers=h).json()
    second = client.post("/api/tests/python/start", headers=h).json()
    assert first["attempt_id"] == second["attempt_id"]
    assert [q["id"] for q in first["questions"]] == [q["id"] for q in second["questions"]]


def test_all_correct_is_advanced(client, seeded, make_user, auth_header):
    h = auth_header(make_user())
    attempt_id = client.post("/api/tests/python/start", headers=h).json()["attempt_id"]
    r = client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=h,
                    json={"answers": correct_answers(seeded, attempt_id)})
    assert r.status_code == 200
    body = r.json()
    assert (body["score"], body["total"], body["percent"], body["level"]) == (10, 10, 100, "advanced")
    assert "not a selection" in body["message"] and "selected" not in body["message"].lower()


def test_partial_answers_give_intermediate(client, seeded, make_user, auth_header):
    h = auth_header(make_user())
    attempt_id = client.post("/api/tests/python/start", headers=h).json()["attempt_id"]
    right = correct_answers(seeded, attempt_id)
    answers = right[:5] + [wrong(a) for a in right[5:8]] + [None, None]
    body = client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=h, json={"answers": answers}).json()
    assert (body["score"], body["level"]) == (5, "intermediate")


def test_result_does_not_reveal_correct_answers(client, seeded, make_user, auth_header):
    h = auth_header(make_user())
    attempt_id = client.post("/api/tests/python/start", headers=h).json()["attempt_id"]
    r = client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=h, json={"answers": [None] * 10})
    assert set(r.json()) == {"attempt_id", "track_slug", "score", "total", "percent", "level", "message"}


def test_cannot_submit_twice(client, seeded, make_user, auth_header):
    h = auth_header(make_user())
    attempt_id = client.post("/api/tests/python/start", headers=h).json()["attempt_id"]
    assert client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=h, json={"answers": [0] * 10}).status_code == 200
    assert client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=h, json={"answers": [0] * 10}).status_code == 409


def test_new_attempt_after_submitting(client, seeded, make_user, auth_header):
    h = auth_header(make_user())
    first = client.post("/api/tests/python/start", headers=h).json()["attempt_id"]
    client.post(f"/api/tests/attempts/{first}/submit", headers=h, json={"answers": [0] * 10})
    assert client.post("/api/tests/python/start", headers=h).json()["attempt_id"] != first


def test_late_submission_rejected(client, seeded, make_user, auth_header):
    h = auth_header(make_user())
    attempt_id = client.post("/api/tests/python/start", headers=h).json()["attempt_id"]
    seeded.get(TestAttempt, attempt_id).started_at = datetime.now(timezone.utc) - timedelta(minutes=32)
    seeded.flush()
    r = client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=h, json={"answers": [0] * 10})
    assert r.status_code == 409 and "Time is over" in r.text


@pytest.mark.parametrize("answers", [[0] * 9, [0] * 11, [4] + [0] * 9, [-1] + [0] * 9])
def test_bad_answer_lists_rejected(client, seeded, make_user, auth_header, answers):
    h = auth_header(make_user())
    attempt_id = client.post("/api/tests/python/start", headers=h).json()["attempt_id"]
    assert client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=h, json={"answers": answers}).status_code == 422


def test_cannot_submit_someone_elses_attempt(client, seeded, make_user, auth_header):
    owner, other = make_user("owner@x.com"), make_user("other@x.com")
    attempt_id = client.post("/api/tests/python/start", headers=auth_header(owner)).json()["attempt_id"]
    r = client.post(f"/api/tests/attempts/{attempt_id}/submit", headers=auth_header(other), json={"answers": [0] * 10})
    assert r.status_code == 404
    assert seeded.get(TestAttempt, attempt_id).submitted_at is None


def test_missing_attempt_404(client, seeded, make_user, auth_header):
    r = client.post("/api/tests/attempts/999999/submit", headers=auth_header(make_user()), json={"answers": []})
    assert r.status_code == 404


def test_my_attempts_lists_only_mine(client, seeded, make_user, auth_header):
    me, other = make_user("me@x.com"), make_user("other@x.com")
    mine = client.post("/api/tests/python/start", headers=auth_header(me)).json()["attempt_id"]
    client.post("/api/tests/devops-cloud/start", headers=auth_header(other))
    client.post(f"/api/tests/attempts/{mine}/submit", headers=auth_header(me), json={"answers": [None] * 10})
    rows = client.get("/api/tests/attempts/me", headers=auth_header(me)).json()
    assert [r["attempt_id"] for r in rows] == [mine]
    assert rows[0]["level"] == "beginner" and rows[0]["score"] == 0 and rows[0]["total"] == 10
