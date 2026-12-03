import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, Enrollment, Program, Submission, Task, Track
from app.seed import run_seed

ADMIN_ROUTES = [
    (method.upper(), path)
    for path, ops in app.openapi()["paths"].items()
    if path.startswith("/api/admin")
    for method in ops
]


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", lambda m: "python" if m.group(0) in ("{slug}", "{code}") else "1", path)


@pytest.fixture
def admin(make_user):
    return make_user("admin@x.com", "admin")


@pytest.fixture
def seeded(db):
    run_seed(db, env="production")
    return db


# ---------- access: every admin endpoint is admin-only ----------

def test_admin_routes_exist():
    assert len(ADMIN_ROUTES) >= 25


@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_every_admin_endpoint_rejects_students_mentors_and_anonymous(client, make_user, auth_header, method, path):
    url = concrete(path)
    student, mentor = make_user("s@x.com"), make_user("m@x.com", "mentor")
    assert client.request(method, url, json={}).status_code == 401
    assert client.request(method, url, headers=auth_header(student), json={}).status_code == 403
    assert client.request(method, url, headers=auth_header(mentor), json={}).status_code == 403


# ---------- stats ----------

def test_stats(client, seeded, admin, make_user, auth_header):
    student = make_user("s@x.com")
    track = seeded.scalar(select(Track).where(Track.slug == "python"))
    p3 = seeded.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    seeded.add_all([Enrollment(user_id=student.id, program_id=p3.id, status="active"),
                    Enrollment(user_id=student.id, program_id=p3.id, status="pending_payment")])
    seeded.flush()
    body = client.get("/api/admin/stats", headers=auth_header(admin)).json()
    assert body["students"] == 1 and body["revenue_inr"] == 499
    assert body["enrollments"] == {"pending_payment": 1, "active": 1, "completed": 0, "cancelled": 0}


# ---------- users ----------

def test_create_mentor_and_login(client, admin, auth_header):
    r = client.post("/api/admin/users", headers=auth_header(admin),
                    json={"name": "Rahul Kulkarni", "email": "Rahul@X.com", "role": "mentor", "password": "MentorPass1"})
    assert r.status_code == 201 and r.json()["role"] == "mentor"
    login = client.post("/api/auth/login", json={"email": "rahul@x.com", "password": "MentorPass1"})
    assert login.status_code == 200


@pytest.mark.parametrize("body", [
    {"name": "Kid", "email": "kid@x.com", "role": "student", "password": "Password12"},
    {"name": "Weak", "email": "w@x.com", "role": "mentor", "password": "short1"},
    {"name": "Weak", "email": "w@x.com", "role": "mentor", "password": "onlyletterslong"},
])
def test_create_user_validation(client, admin, auth_header, body):
    assert client.post("/api/admin/users", headers=auth_header(admin), json=body).status_code == 422


def test_create_user_duplicate(client, admin, auth_header):
    body = {"name": "Dup", "email": "admin@x.com", "role": "mentor", "password": "Password12"}
    assert client.post("/api/admin/users", headers=auth_header(admin), json=body).status_code == 409


def test_list_and_filter_users(client, admin, make_user, auth_header):
    make_user("asha@x.com")
    make_user("mona@x.com", "mentor")
    h = auth_header(admin)
    assert [u["email"] for u in client.get("/api/admin/users?role=mentor", headers=h).json()] == ["mona@x.com"]
    assert [u["email"] for u in client.get("/api/admin/users?q=ASHA", headers=h).json()] == ["asha@x.com"]


def test_deactivate_user_blocks_login(client, admin, make_user, auth_header):
    user = make_user("bad@x.com")
    r = client.patch(f"/api/admin/users/{user.id}", headers=auth_header(admin), json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert client.post("/api/auth/login", json={"email": "bad@x.com", "password": "Passw0rd!"}).status_code == 401


def test_admin_cannot_lock_themselves_out(client, admin, auth_header):
    h = auth_header(admin)
    assert client.patch(f"/api/admin/users/{admin.id}", headers=h, json={"is_active": False}).status_code == 409
    assert client.patch(f"/api/admin/users/{admin.id}", headers=h, json={"role": "mentor"}).status_code == 409
    assert client.patch(f"/api/admin/users/{admin.id}", headers=h, json={"name": "New Name"}).status_code == 200
    assert client.patch("/api/admin/users/999999", headers=h, json={"name": "Ghost"}).status_code == 404


# ---------- enrolments ----------

def test_list_and_cancel_enrolments(client, seeded, admin, make_user, auth_header):
    student = make_user("s@x.com")
    track = seeded.scalar(select(Track).where(Track.slug == "python"))
    p3 = seeded.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    e = Enrollment(user_id=student.id, program_id=p3.id, status="pending_payment")
    seeded.add(e)
    seeded.flush()
    h = auth_header(admin)
    assert [x["id"] for x in client.get("/api/admin/enrollments?status=pending_payment", headers=h).json()] == [e.id]
    assert client.post(f"/api/admin/enrollments/{e.id}/cancel", headers=h).json()["status"] == "cancelled"
    assert client.post(f"/api/admin/enrollments/{e.id}/cancel", headers=h).status_code == 409


# ---------- tracks, programs, tasks ----------

def test_new_track_starts_hidden_then_published(client, admin, auth_header):
    h = auth_header(admin)
    r = client.post("/api/admin/tracks", headers=h, json={"slug": "cloud-native", "title": "Cloud Native"})
    assert r.status_code == 201 and r.json()["is_active"] is False
    assert "cloud-native" not in {t["slug"] for t in client.get("/api/tracks").json()}
    client.patch("/api/admin/tracks/cloud-native", headers=h, json={"is_active": True})
    assert "cloud-native" in {t["slug"] for t in client.get("/api/tracks").json()}
    assert client.post("/api/admin/tracks", headers=h, json={"slug": "cloud-native", "title": "Again"}).status_code == 409
    assert client.post("/api/admin/tracks", headers=h, json={"slug": "Bad Slug", "title": "Bad"}).status_code == 422


def test_programs_and_tasks(client, admin, auth_header):
    h = auth_header(admin)
    client.post("/api/admin/tracks", headers=h, json={"slug": "new-track", "title": "New Track"})
    p = client.post("/api/admin/tracks/new-track/programs", headers=h, json={"months": 3, "price_inr": 599})
    assert p.status_code == 201 and p.json()["total_weeks"] == 12
    assert client.post("/api/admin/tracks/new-track/programs", headers=h,
                       json={"months": 3, "price_inr": 1}).status_code == 409
    assert client.post("/api/admin/tracks/new-track/programs", headers=h,
                       json={"months": 4, "price_inr": 1}).status_code == 422
    pid = p.json()["id"]
    assert client.patch(f"/api/admin/programs/{pid}", headers=h, json={"price_inr": 549}).json()["price_inr"] == 549

    task = {"week_no": 1, "title": "Hello world", "brief": "Print hello and push to GitHub."}
    t = client.post(f"/api/admin/programs/{pid}/tasks", headers=h, json=task)
    assert t.status_code == 201
    assert client.post(f"/api/admin/programs/{pid}/tasks", headers=h, json=task).status_code == 409
    assert client.post(f"/api/admin/programs/{pid}/tasks", headers=h, json={**task, "week_no": 13}).status_code == 422
    tid = t.json()["id"]
    assert client.patch(f"/api/admin/tasks/{tid}", headers=h, json={"title": "Hello, world"}).json()["title"] == "Hello, world"
    assert [x["week_no"] for x in client.get(f"/api/admin/programs/{pid}/tasks", headers=h).json()] == [1]
    assert client.delete(f"/api/admin/tasks/{tid}", headers=h).status_code == 204
    assert client.get(f"/api/admin/programs/{pid}/tasks", headers=h).json() == []
    assert client.get("/api/admin/programs/999999/tasks", headers=h).status_code == 404
    assert client.patch("/api/admin/tracks/nope", headers=h, json={"title": "Nope"}).status_code == 404


def test_cannot_delete_task_with_submissions(client, seeded, admin, make_user, auth_header):
    student = make_user("s@x.com")
    task = seeded.scalar(select(Task).order_by(Task.id).limit(1))
    e = Enrollment(user_id=student.id, program_id=task.program_id, status="active")
    seeded.add(e)
    seeded.flush()
    seeded.add(Submission(enrollment_id=e.id, task_id=task.id, url="https://github.com/x/y"))
    seeded.flush()
    assert client.delete(f"/api/admin/tasks/{task.id}", headers=auth_header(admin)).status_code == 409


# ---------- questions ----------

def test_questions_admin_sees_answers_and_can_retire(client, seeded, admin, auth_header):
    h = auth_header(admin)
    new = {"text": "What does len('abc') return?", "options": ["1", "2", "3", "4"], "correct_index": 2}
    r = client.post("/api/admin/tracks/python/questions", headers=h, json=new)
    assert r.status_code == 201 and r.json()["status"] == "approved" and r.json()["correct_index"] == 2
    qid = r.json()["id"]
    assert client.patch(f"/api/admin/questions/{qid}", headers=h, json={"status": "draft"}).json()["status"] == "draft"
    drafts = client.get("/api/admin/tracks/python/questions?status=draft", headers=h).json()
    assert [q["id"] for q in drafts] == [qid]
    assert client.patch(f"/api/admin/questions/{qid}", headers=h, json={"text": "changed"}).status_code == 422
    bad = {**new, "options": ["1", "1", "2", "3"]}
    assert client.post("/api/admin/tracks/python/questions", headers=h, json=bad).status_code == 422


# ---------- quizzes ----------

def quiz_body(**over):
    now = datetime.now(timezone.utc)
    body = {
        "title": "Weekend quiz",
        "prize_text": "Top 3 get a free 3-month program",
        "starts_at": (now + timedelta(days=1)).isoformat(),
        "ends_at": (now + timedelta(days=2)).isoformat(),
        "questions": [{"text": "Which tag makes a link?", "options": ["<a>", "<p>", "<b>", "<i>"], "correct_index": 0}],
    }
    body.update(over)
    return body


def test_create_and_publish_quiz(client, admin, auth_header):
    h = auth_header(admin)
    r = client.post("/api/admin/quizzes", headers=h, json=quiz_body())
    assert r.status_code == 201 and r.json()["question_count"] == 1 and not r.json()["is_published"]
    qid = r.json()["id"]
    assert client.get("/api/quizzes").json() == []
    assert client.patch(f"/api/admin/quizzes/{qid}", headers=h, json={"is_published": True}).json()["is_published"]
    assert [q["id"] for q in client.get("/api/quizzes").json()] == [qid]
    assert [q["id"] for q in client.get("/api/admin/quizzes", headers=h).json()] == [qid]


def test_quiz_validation(client, admin, auth_header):
    h = auth_header(admin)
    now = datetime.now(timezone.utc)
    backwards = quiz_body(starts_at=now.isoformat(), ends_at=(now - timedelta(hours=1)).isoformat())
    assert client.post("/api/admin/quizzes", headers=h, json=backwards).status_code == 422
    naive = quiz_body(starts_at="2026-12-10T18:00:00", ends_at="2026-12-10T19:00:00")
    assert client.post("/api/admin/quizzes", headers=h, json=naive).status_code == 422
    assert client.post("/api/admin/quizzes", headers=h, json=quiz_body(questions=[])).status_code == 422
    assert client.post("/api/admin/quizzes", headers=h, json=quiz_body(price_inr=10)).status_code == 422  # no fees


def test_quiz_update_keeps_window_valid(client, admin, auth_header):
    h = auth_header(admin)
    qid = client.post("/api/admin/quizzes", headers=h, json=quiz_body()).json()["id"]
    past = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    assert client.patch(f"/api/admin/quizzes/{qid}", headers=h, json={"ends_at": past}).status_code == 422
    assert client.patch("/api/admin/quizzes/999999", headers=h, json={"title": "Ghost quiz"}).status_code == 404


def test_admin_changes_are_audited(client, admin, auth_header, db):
    h = auth_header(admin)
    client.post("/api/admin/tracks", headers=h, json={"slug": "audited", "title": "Audited"})
    client.post("/api/admin/quizzes", headers=h, json=quiz_body())
    actions = set(db.scalars(select(AuditLog.action).where(AuditLog.actor_id == admin.id)))
    assert {"track.create", "quiz.create"} <= actions

