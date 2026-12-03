import pytest
from sqlalchemy import select

from app.models import AuditLog, Enrollment, Program, Submission, Task, Track
from app.seed import run_seed

GOOD_URL = "https://github.com/priya/project"
FEEDBACK = "Clear README and good tests. Next time, handle empty input."


@pytest.fixture
def world(db, client, make_user, auth_header):
    """A seeded catalogue, one active python enrolment (all weeks open) with an assigned mentor."""
    run_seed(db, env="production")
    student = make_user("student@x.com")
    mentor = make_user("mentor@x.com", "mentor")
    other_mentor = make_user("other-mentor@x.com", "mentor")
    admin = make_user("admin@x.com", "admin")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    eid = client.post("/api/enrollments", headers=auth_header(student), json={"program_id": program.id}).json()[
        "enrollment"
    ]["id"]
    client.post(f"/api/admin/enrollments/{eid}/activate", headers=auth_header(admin), json={"unlock_all": True})
    r = client.post(f"/api/admin/enrollments/{eid}/assign-mentor", headers=auth_header(admin),
                    json={"mentor_id": mentor.id})
    assert r.status_code == 200 and r.json()["mentor_name"] == mentor.name
    tasks = db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no)).all()
    return {"student": student, "mentor": mentor, "other_mentor": other_mentor, "admin": admin,
            "eid": eid, "tasks": tasks}


def submit(client, auth_header, world, week=1):
    r = client.post(f"/api/tasks/{world['tasks'][week - 1].id}/submissions",
                    headers=auth_header(world["student"]), json={"url": GOOD_URL, "notes": "please review"})
    assert r.status_code == 201
    return r.json()["id"]


def review(client, auth_header, who, sid, decision="approved", score=8, feedback=FEEDBACK):
    return client.post(f"/api/mentor/submissions/{sid}/review", headers=auth_header(who),
                       json={"score": score, "feedback": feedback, "decision": decision})


# ---------- queue ----------

def test_queue_shows_assigned_students_only(client, auth_header, world):
    sid = submit(client, auth_header, world)
    mine = client.get("/api/mentor/queue", headers=auth_header(world["mentor"])).json()
    assert [i["submission_id"] for i in mine] == [sid]
    assert mine[0]["week_no"] == 1 and mine[0]["attempt_no"] == 1 and mine[0]["student_name"]
    assert client.get("/api/mentor/queue", headers=auth_header(world["other_mentor"])).json() == []


def test_admin_sees_whole_queue(client, auth_header, world):
    sid = submit(client, auth_header, world)
    assert [i["submission_id"] for i in client.get("/api/mentor/queue", headers=auth_header(world["admin"])).json()] == [sid]


def test_students_cannot_use_mentor_endpoints(client, auth_header, world):
    sid = submit(client, auth_header, world)
    assert client.get("/api/mentor/queue", headers=auth_header(world["student"])).status_code == 403
    assert review(client, auth_header, world["student"], sid).status_code == 403
    assert client.get("/api/mentor/queue").status_code == 401


def test_queue_counts_resubmission_attempts(client, auth_header, world, db):
    sid = submit(client, auth_header, world)
    review(client, auth_header, world["mentor"], sid, decision="changes_requested", score=4)
    submit(client, auth_header, world)
    queue = client.get("/api/mentor/queue", headers=auth_header(world["mentor"])).json()
    assert [i["attempt_no"] for i in queue] == [2]


# ---------- review ----------

def test_approve_records_review_and_audit(client, auth_header, world, db):
    sid = submit(client, auth_header, world)
    r = review(client, auth_header, world["mentor"], sid)
    assert r.status_code == 200
    body = r.json()
    assert body["submission"]["status"] == "approved" and body["submission"]["score"] == 8
    assert body["enrollment_status"] == "active"
    sub = db.get(Submission, sid)
    assert sub.reviewed_by == world["mentor"].id and sub.reviewed_at is not None
    log = db.scalar(select(AuditLog).where(AuditLog.entity == "submission", AuditLog.entity_id == sid))
    assert log.action == "submission.approved" and log.actor_id == world["mentor"].id


def test_changes_requested_lets_student_resubmit(client, auth_header, world):
    sid = submit(client, auth_header, world)
    review(client, auth_header, world["mentor"], sid, decision="changes_requested", score=5)
    submit(client, auth_header, world)  # asserts 201


def test_student_sees_feedback(client, auth_header, world):
    sid = submit(client, auth_header, world)
    review(client, auth_header, world["mentor"], sid)
    mine = client.get("/api/submissions/me", headers=auth_header(world["student"])).json()
    assert mine[0]["feedback"] == FEEDBACK and mine[0]["score"] == 8


def test_other_mentor_cannot_review(client, auth_header, world, db):
    sid = submit(client, auth_header, world)
    assert review(client, auth_header, world["other_mentor"], sid).status_code == 404
    assert db.get(Submission, sid).status == "pending"


def test_admin_can_review_any(client, auth_header, world):
    sid = submit(client, auth_header, world)
    assert review(client, auth_header, world["admin"], sid).status_code == 200


def test_cannot_review_twice(client, auth_header, world):
    sid = submit(client, auth_header, world)
    review(client, auth_header, world["mentor"], sid)
    assert review(client, auth_header, world["mentor"], sid).status_code == 409


def test_review_missing_submission(client, auth_header, world):
    assert review(client, auth_header, world["mentor"], 999999).status_code == 404


@pytest.mark.parametrize("body", [
    {"score": 11, "feedback": FEEDBACK, "decision": "approved"},
    {"score": -1, "feedback": FEEDBACK, "decision": "approved"},
    {"score": 8, "feedback": "ok", "decision": "approved"},
    {"score": 8, "feedback": FEEDBACK, "decision": "maybe"},
    {"score": 8, "feedback": FEEDBACK, "decision": "approved", "status": "approved"},
])
def test_review_validation(client, auth_header, world, body):
    sid = submit(client, auth_header, world)
    r = client.post(f"/api/mentor/submissions/{sid}/review", headers=auth_header(world["mentor"]), json=body)
    assert r.status_code == 422


def test_enrolment_completes_when_every_task_is_approved(client, auth_header, world, db):
    for week in range(1, len(world["tasks"]) + 1):
        sid = submit(client, auth_header, world, week)
        last = review(client, auth_header, world["mentor"], sid).json()
    assert last["enrollment_status"] == "completed"
    assert db.get(Enrollment, world["eid"]).status == "completed"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "enrollment.complete"))


def test_not_complete_while_a_task_is_missing(client, auth_header, world):
    for week in range(1, len(world["tasks"])):
        sid = submit(client, auth_header, world, week)
        last = review(client, auth_header, world["mentor"], sid).json()
    assert last["enrollment_status"] == "active"


# ---------- assign mentor ----------

def test_assign_mentor_rules(client, auth_header, world):
    eid, admin = world["eid"], world["admin"]
    url = f"/api/admin/enrollments/{eid}/assign-mentor"
    assert client.post(url, headers=auth_header(admin), json={"mentor_id": world["student"].id}).status_code == 422
    assert client.post(url, headers=auth_header(admin), json={"mentor_id": 999999}).status_code == 422
    assert client.post(url, headers=auth_header(world["mentor"]), json={"mentor_id": world["mentor"].id}).status_code == 403
    assert client.post("/api/admin/enrollments/999999/assign-mentor", headers=auth_header(admin),
                       json={"mentor_id": world["mentor"].id}).status_code == 404


def test_reassigned_mentor_takes_over_queue(client, auth_header, world):
    sid = submit(client, auth_header, world)
    client.post(f"/api/admin/enrollments/{world['eid']}/assign-mentor", headers=auth_header(world["admin"]),
                json={"mentor_id": world["other_mentor"].id})
    assert client.get("/api/mentor/queue", headers=auth_header(world["mentor"])).json() == []
    assert review(client, auth_header, world["mentor"], sid).status_code == 404
    assert review(client, auth_header, world["other_mentor"], sid).status_code == 200
