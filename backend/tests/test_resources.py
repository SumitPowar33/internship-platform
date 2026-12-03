from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, Enrollment, KnowledgeDoc, Program, Resource, Track
from app.seed import run_seed

VIDEO = {"track_slug": "python", "week_no": 1, "kind": "video", "title": "Reading CSV files in Python",
         "url": "https://www.youtube.com/watch?v=abc123", "description": "csv.reader and next(reader)", "minutes": 18}


@pytest.fixture
def world(db, make_user):
    run_seed(db, env="production")
    student, other = make_user("s@x.com"), make_user("o@x.com")
    mentor, admin = make_user("m@x.com", "mentor"), make_user("a@x.com", "admin")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    p3 = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    e = Enrollment(user_id=student.id, program_id=p3.id, status="active", start_date=date.today())
    db.add(e)
    db.flush()
    return {"student": student, "other": other, "mentor": mentor, "admin": admin, "enrollment": e, "track": track}


def add(client, auth_header, who, **over):
    return client.post("/api/resources", headers=auth_header(who), json={**VIDEO, **over})


def listing(client, auth_header, who, **params):
    return client.get("/api/resources", headers=auth_header(who), params={"track_slug": "python", **params})


# ---------- adding ----------

def test_mentor_adds_resource_and_ai_gets_a_copy(client, auth_header, world, db):
    r = add(client, auth_header, world["mentor"])
    assert r.status_code == 201 and r.json()["kind"] == "video"
    res = db.get(Resource, r.json()["id"])
    doc = db.get(KnowledgeDoc, res.knowledge_doc_id)
    assert doc.title == "Resource · Reading CSV files in Python"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "resource.create"))


def test_ai_mentor_cites_the_resource(client, auth_header, world):
    add(client, auth_header, world["mentor"])
    body = client.post("/api/ai/chat", headers=auth_header(world["student"]),
                       json={"track_slug": "python", "message": "how to read csv files with next(reader)"}).json()
    assert body["sources"] == ["Resource · Reading CSV files in Python"]


def test_students_cannot_add(client, auth_header, world):
    assert add(client, auth_header, world["student"]).status_code == 403


@pytest.mark.parametrize("over", [
    {"url": "http://youtube.com/x"}, {"url": "https://localhost/x"}, {"url": "https://a b.com"},
    {"url": "https://user@youtube.com/x"}, {"kind": "podcast"}, {"week_no": 0}, {"title": "ab"},
    {"track_slug": "nope"},
])
def test_add_validation(client, auth_header, world, over):
    assert add(client, auth_header, world["admin"], **over).status_code in (404, 422)


def test_add_survives_ai_outage(client, auth_header, world, db, monkeypatch):
    from app.services.ai import AIProviderError

    class Broken:
        def embed(self, texts):
            raise AIProviderError("down")

    monkeypatch.setattr("app.routers.resources.get_embedder", lambda: Broken())
    r = add(client, auth_header, world["mentor"])
    assert r.status_code == 201 and db.get(Resource, r.json()["id"]).knowledge_doc_id is None


# ---------- listing ----------

def test_student_sees_open_weeks_and_general_resources_only(client, auth_header, world):
    add(client, auth_header, world["mentor"], week_no=1, title="Week one video")
    add(client, auth_header, world["mentor"], week_no=2, title="Week two video")
    add(client, auth_header, world["mentor"], week_no=None, kind="cheat_sheet", title="Python cheat sheet")
    body = listing(client, auth_header, world["student"]).json()
    assert body["current_week"] == 1
    assert {i["title"] for i in body["items"]} == {"Week one video", "Python cheat sheet"}


def test_later_weeks_appear_as_they_unlock(client, auth_header, world, db):
    add(client, auth_header, world["mentor"], week_no=2, title="Week two video")
    world["enrollment"].start_date = date.today() - timedelta(days=8)
    db.flush()
    assert [i["title"] for i in listing(client, auth_header, world["student"]).json()["items"]] == ["Week two video"]


def test_staff_see_every_week(client, auth_header, world):
    add(client, auth_header, world["mentor"], week_no=5)
    body = listing(client, auth_header, world["mentor"]).json()
    assert body["current_week"] is None and body["total"] == 1


def test_not_enrolled_student_is_refused(client, auth_header, world):
    add(client, auth_header, world["mentor"])
    assert listing(client, auth_header, world["other"]).status_code == 403
    assert client.get("/api/resources", headers=auth_header(world["student"]),
                      params={"track_slug": "devops-cloud"}).status_code == 403


def test_pending_payment_student_is_refused(client, auth_header, world, db):
    world["enrollment"].status = "pending_payment"
    db.flush()
    assert listing(client, auth_header, world["student"]).status_code == 403


def test_filters_and_search(client, auth_header, world):
    add(client, auth_header, world["mentor"], title="CSV video")
    add(client, auth_header, world["mentor"], kind="pdf", title="Week 1 notes", url="https://example.com/n.pdf",
        description="Files and folders", pages=12)
    h = world["student"]
    assert [i["title"] for i in listing(client, auth_header, h, kind="pdf").json()["items"]] == ["Week 1 notes"]
    assert [i["title"] for i in listing(client, auth_header, h, q="FOLDERS").json()["items"]] == ["Week 1 notes"]
    assert listing(client, auth_header, h, week=1).json()["total"] == 2
    assert listing(client, auth_header, h, kind="podcast").status_code == 422


# ---------- done marks ----------

def test_mark_done_and_undo(client, auth_header, world):
    rid = add(client, auth_header, world["mentor"]).json()["id"]
    h = auth_header(world["student"])
    assert client.put(f"/api/resources/{rid}/done", headers=h).status_code == 204
    assert client.put(f"/api/resources/{rid}/done", headers=h).status_code == 204  # idempotent
    body = listing(client, auth_header, world["student"]).json()
    assert body["done"] == 1 and body["items"][0]["done"] is True
    assert client.delete(f"/api/resources/{rid}/done", headers=h).status_code == 204
    assert listing(client, auth_header, world["student"]).json()["done"] == 0


def test_done_marks_are_per_user(client, auth_header, world, db):
    rid = add(client, auth_header, world["mentor"]).json()["id"]
    client.put(f"/api/resources/{rid}/done", headers=auth_header(world["student"]))
    assert listing(client, auth_header, world["mentor"]).json()["items"][0]["done"] is False


def test_cannot_mark_locked_or_unrelated_resources(client, auth_header, world):
    locked = add(client, auth_header, world["mentor"], week_no=3).json()["id"]
    assert client.put(f"/api/resources/{locked}/done", headers=auth_header(world["student"])).status_code == 404
    open_ = add(client, auth_header, world["mentor"]).json()["id"]
    assert client.put(f"/api/resources/{open_}/done", headers=auth_header(world["other"])).status_code == 404
    assert client.put("/api/resources/999999/done", headers=auth_header(world["student"])).status_code == 404


# ---------- edit and remove ----------

def test_edit_updates_ai_copy(client, auth_header, world, db):
    rid = add(client, auth_header, world["mentor"]).json()["id"]
    old_doc = db.get(Resource, rid).knowledge_doc_id
    r = client.patch(f"/api/resources/{rid}", headers=auth_header(world["admin"]),
                     json={"title": "CSV files, step by step", "url": "https://www.youtube.com/watch?v=xyz"})
    assert r.status_code == 200 and r.json()["title"] == "CSV files, step by step"
    res = db.get(Resource, rid)
    assert res.knowledge_doc_id != old_doc and db.get(KnowledgeDoc, old_doc) is None
    assert client.patch(f"/api/resources/{rid}", headers=auth_header(world["admin"]),
                        json={"url": "http://x.com"}).status_code == 422
    assert client.patch(f"/api/resources/{rid}", headers=auth_header(world["student"]),
                        json={"title": "Hacked"}).status_code == 403


def test_remove_hides_resource_and_ai_copy(client, auth_header, world, db):
    rid = add(client, auth_header, world["mentor"]).json()["id"]
    doc_id = db.get(Resource, rid).knowledge_doc_id
    assert client.delete(f"/api/resources/{rid}", headers=auth_header(world["mentor"])).status_code == 204
    assert listing(client, auth_header, world["student"]).json()["total"] == 0
    assert db.get(KnowledgeDoc, doc_id) is None
    assert client.delete(f"/api/resources/{rid}", headers=auth_header(world["mentor"])).status_code == 404
