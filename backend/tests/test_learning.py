from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, Enrollment, Program, Submission, Task, Track
from app.seed import run_seed
from app.services.payments import ManualPaymentProvider, get_payment_provider
from app.services.progress import current_week


@pytest.fixture
def seeded(db):
    run_seed(db, env="production")
    return db


def program_id(db, slug="python", months=3):
    track = db.scalar(select(Track).where(Track.slug == slug))
    return db.scalar(select(Program.id).where(Program.track_id == track.id, Program.months == months))


def task_id(db, week, slug="python", months=3):
    return db.scalar(select(Task.id).where(Task.program_id == program_id(db, slug, months), Task.week_no == week))


@pytest.fixture
def student(make_user):
    return make_user("student@x.com")


@pytest.fixture
def admin(make_user):
    return make_user("admin@x.com", "admin")


def enroll(client, h, pid):
    return client.post("/api/enrollments", headers=h, json={"program_id": pid})


def active_enrollment(client, seeded, student, admin, auth_header, start=None, unlock_all=False):
    eid = enroll(client, auth_header(student), program_id(seeded)).json()["enrollment"]["id"]
    body = {"unlock_all": unlock_all}
    if start:
        body["start_date"] = start.isoformat()
    r = client.post(f"/api/admin/enrollments/{eid}/activate", headers=auth_header(admin), json=body)
    assert r.status_code == 200
    return eid


GOOD_URL = "https://github.com/priya/expense-tracker"


# ---------- week unlocking (pure) ----------

def test_current_week_rules():
    e = Enrollment(status="active", start_date=date(2026, 1, 1), unlock_all=False)
    assert current_week(e, 12, today=date(2026, 1, 1)) == 1
    assert current_week(e, 12, today=date(2026, 1, 7)) == 1
    assert current_week(e, 12, today=date(2026, 1, 8)) == 2
    assert current_week(e, 12, today=date(2026, 12, 31)) == 12
    assert current_week(e, 12, today=date(2025, 12, 31)) == 0
    e.unlock_all = True
    assert current_week(e, 12, today=date(2026, 1, 1)) == 12
    assert current_week(Enrollment(status="pending_payment", start_date=None), 12) == 0


# ---------- payments ----------

def test_manual_payment_provider_is_default():
    provider = get_payment_provider()
    assert isinstance(provider, ManualPaymentProvider)
    assert provider.create_order(1, 499).status == "pending"


def test_unknown_payment_provider_fails_loudly(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "payment_provider", "razorpay")
    with pytest.raises(RuntimeError):
        get_payment_provider()


# ---------- enrolment ----------

def test_enroll_creates_pending_payment(client, seeded, student, auth_header):
    r = enroll(client, auth_header(student), program_id(seeded))
    assert r.status_code == 201
    body = r.json()
    assert body["enrollment"]["status"] == "pending_payment"
    assert body["payment"] == {**body["payment"], "provider": "manual", "amount_inr": 499, "status": "pending"}


def test_enroll_needs_login_and_student_role(client, seeded, make_user, auth_header):
    assert enroll(client, {}, program_id(seeded)).status_code == 401
    assert enroll(client, auth_header(make_user("m@x.com", "mentor")), program_id(seeded)).status_code == 403


def test_enroll_unknown_or_inactive_program(client, seeded, student, auth_header):
    assert enroll(client, auth_header(student), 999999).status_code == 404
    seeded.scalar(select(Track).where(Track.slug == "python")).is_active = False
    seeded.flush()
    assert enroll(client, auth_header(student), program_id(seeded)).status_code == 404


def test_one_open_enrolment_per_track(client, seeded, student, auth_header):
    h = auth_header(student)
    assert enroll(client, h, program_id(seeded, months=3)).status_code == 201
    assert enroll(client, h, program_id(seeded, months=6)).status_code == 409
    assert enroll(client, h, program_id(seeded, slug="devops-cloud")).status_code == 201


def test_my_enrollments_only_mine(client, seeded, student, make_user, auth_header):
    enroll(client, auth_header(student), program_id(seeded))
    enroll(client, auth_header(make_user("other@x.com")), program_id(seeded, slug="devops-cloud"))
    rows = client.get("/api/enrollments/me", headers=auth_header(student)).json()
    assert [r["track_slug"] for r in rows] == ["python"]


# ---------- activation (admin) ----------

def test_only_admin_can_activate(client, seeded, student, make_user, auth_header):
    eid = enroll(client, auth_header(student), program_id(seeded)).json()["enrollment"]["id"]
    for who in (student, make_user("m@x.com", "mentor")):
        assert client.post(f"/api/admin/enrollments/{eid}/activate", headers=auth_header(who)).status_code == 403


def test_activate_sets_start_and_audits(client, seeded, student, admin, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header)
    e = seeded.get(Enrollment, eid)
    assert e.status == "active" and e.start_date == date.today()
    log = seeded.scalar(select(AuditLog).where(AuditLog.entity_id == eid))
    assert (log.action, log.actor_id) == ("enrollment.activate", admin.id)


def test_activate_twice_or_missing(client, seeded, student, admin, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header)
    assert client.post(f"/api/admin/enrollments/{eid}/activate", headers=auth_header(admin)).status_code == 409
    assert client.post("/api/admin/enrollments/999999/activate", headers=auth_header(admin)).status_code == 404


# ---------- tasks ----------

def test_tasks_hidden_until_payment_confirmed(client, seeded, student, auth_header):
    eid = enroll(client, auth_header(student), program_id(seeded)).json()["enrollment"]["id"]
    assert client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(student)).status_code == 409


def test_week_one_open_rest_locked(client, seeded, student, admin, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header)
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(student)).json()
    assert len(tasks) == 12
    assert tasks[0]["unlocked"] and tasks[0]["brief"]
    assert not tasks[1]["unlocked"] and tasks[1]["brief"] is None and tasks[1]["title"]


def test_weeks_unlock_over_time(client, seeded, student, admin, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header, start=date.today() - timedelta(days=15))
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(student)).json()
    assert [t["unlocked"] for t in tasks[:4]] == [True, True, True, False]


def test_unlock_all_for_testing(client, seeded, student, admin, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header, unlock_all=True)
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(student)).json()
    assert all(t["unlocked"] for t in tasks)


def test_other_student_cannot_see_tasks(client, seeded, student, admin, make_user, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header)
    other = make_user("other@x.com")
    assert client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(other)).status_code == 404


def test_only_assigned_mentor_can_see_tasks(client, seeded, student, admin, make_user, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header)
    mine, theirs = make_user("m1@x.com", "mentor"), make_user("m2@x.com", "mentor")
    seeded.get(Enrollment, eid).mentor_id = mine.id
    seeded.flush()
    assert client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(mine)).status_code == 200
    assert client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(theirs)).status_code == 404
    assert client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(admin)).status_code == 200


def test_completed_enrollment_shows_all_weeks(client, seeded, student, admin, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header)
    seeded.get(Enrollment, eid).status = "completed"
    seeded.flush()
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=auth_header(student)).json()
    assert all(t["unlocked"] for t in tasks)


# ---------- submissions ----------

def submit(client, h, tid, url=GOOD_URL, notes="done"):
    return client.post(f"/api/tasks/{tid}/submissions", headers=h, json={"url": url, "notes": notes})


def test_submit_week_one(client, seeded, student, admin, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    r = submit(client, auth_header(student), task_id(seeded, 1))
    assert r.status_code == 201 and r.json()["status"] == "pending"


@pytest.mark.parametrize("url", [
    "http://github.com/x", "github.com/x", "https://", "https://localhost/x",
    "https://user:pass@github.com/x", "https://github.com/a b", "javascript:alert(1)",
])
def test_submit_rejects_bad_links(client, seeded, student, admin, auth_header, url):
    active_enrollment(client, seeded, student, admin, auth_header)
    assert submit(client, auth_header(student), task_id(seeded, 1), url=url).status_code == 422


def test_submit_rejects_long_notes(client, seeded, student, admin, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    assert submit(client, auth_header(student), task_id(seeded, 1), notes="x" * 2001).status_code == 422


def test_cannot_submit_locked_week(client, seeded, student, admin, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    r = submit(client, auth_header(student), task_id(seeded, 2))
    assert r.status_code == 409 and "not open" in r.text


def test_cannot_submit_before_payment(client, seeded, student, auth_header):
    enroll(client, auth_header(student), program_id(seeded))
    assert submit(client, auth_header(student), task_id(seeded, 1)).status_code == 409


def test_cannot_submit_to_program_not_enrolled(client, seeded, student, admin, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    assert submit(client, auth_header(student), task_id(seeded, 1, slug="devops-cloud")).status_code == 404
    assert submit(client, auth_header(student), 999999).status_code == 404


def test_one_pending_submission_at_a_time(client, seeded, student, admin, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    h, tid = auth_header(student), task_id(seeded, 1)
    assert submit(client, h, tid).status_code == 201
    r = submit(client, h, tid)
    assert r.status_code == 409 and "waiting for review" in r.text


def test_resubmit_after_changes_requested_and_history_kept(client, seeded, student, admin, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    h, tid = auth_header(student), task_id(seeded, 1)
    first = submit(client, h, tid).json()["id"]
    seeded.get(Submission, first).status = "changes_requested"
    seeded.flush()
    assert submit(client, h, tid, url=GOOD_URL + "-v2").status_code == 201
    history = client.get("/api/submissions/me", headers=h).json()
    assert [s["status"] for s in history] == ["pending", "changes_requested"]


def test_no_resubmit_after_approval(client, seeded, student, admin, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    h, tid = auth_header(student), task_id(seeded, 1)
    first = submit(client, h, tid).json()["id"]
    seeded.get(Submission, first).status = "approved"
    seeded.flush()
    assert submit(client, h, tid).status_code == 409


def test_mentors_and_admins_cannot_submit(client, seeded, make_user, auth_header):
    tid = task_id(seeded, 1)
    for role in ("mentor", "admin"):
        assert submit(client, auth_header(make_user(f"{role}@x.com", role)), tid).status_code == 403


def test_latest_submission_shown_on_task(client, seeded, student, admin, auth_header):
    eid = active_enrollment(client, seeded, student, admin, auth_header)
    h = auth_header(student)
    submit(client, h, task_id(seeded, 1))
    tasks = client.get(f"/api/enrollments/{eid}/tasks", headers=h).json()
    assert tasks[0]["latest_submission"]["status"] == "pending"
    assert tasks[1]["latest_submission"] is None


def test_my_submissions_only_mine(client, seeded, student, admin, make_user, auth_header):
    active_enrollment(client, seeded, student, admin, auth_header)
    submit(client, auth_header(student), task_id(seeded, 1))
    other = make_user("other@x.com")
    assert client.get("/api/submissions/me", headers=auth_header(other)).json() == []
