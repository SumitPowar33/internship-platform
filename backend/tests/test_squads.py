from datetime import date

import pytest
from sqlalchemy import select

from app.models import Enrollment, Notification, Program, Track
from app.services.ai import AIProviderError

REPO = "https://github.com/team-alpha/expense-app"


@pytest.fixture
def world(db, make_user):
    from app.seed import run_seed

    run_seed(db, env="production")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    students = []
    for i in range(4):
        u = make_user(f"s{i}@x.com")
        db.add(Enrollment(user_id=u.id, program_id=program.id, status="active", start_date=date.today()))
        students.append(u)
    db.flush()
    return {"s": students, "mentor": make_user("m@x.com", "mentor"), "mentor2": make_user("m2@x.com", "mentor"),
            "admin": make_user("a@x.com", "admin"), "outsider": make_user("o@x.com")}


def create(client, auth_header, w, members=None, **kw):
    members = members if members is not None else [w["s"][0].id, w["s"][1].id, w["s"][2].id]
    body = {"track_slug": "python", "name": "Team Alpha", "repo_url": REPO + ".git", "member_ids": members, **kw}
    return client.post("/api/squads", headers=auth_header(w["mentor"]), json=body)


def test_full_sprint(client, auth_header, world, db):
    s0, s1, s2 = world["s"][:3]
    squad = create(client, auth_header, world).json()
    assert squad["repo_url"] == REPO and squad["can_manage"] and len(squad["member_list"]) == 3
    assert db.scalar(select(Notification).where(Notification.user_id == s0.id, Notification.link == f"/squads/{squad['id']}"))
    sid = squad["id"]

    drafts = client.post(f"/api/squads/{sid}/tickets/draft", headers=auth_header(world["mentor"]), json={"week_no": 1}).json()
    assert len(drafts) >= 2 and drafts[0]["title"].startswith("Set up the repo")
    board = client.post(f"/api/squads/{sid}/tickets", headers=auth_header(world["mentor"]), json=drafts[:3]).json()
    assert [t["status"] for t in board["tickets"]] == ["todo"] * 3
    t1, t2 = board["tickets"][0]["id"], board["tickets"][1]["id"]

    def patch(user, tid, **body):
        return client.patch(f"/api/squads/{sid}/tickets/{tid}", headers=auth_header(user), json=body)

    assert patch(s0, t1, take=True, status="doing").status_code == 200
    assert patch(s1, t1, take=True).status_code == 409  # already taken
    assert patch(s0, t1, status="review").status_code == 422  # no PR yet
    assert patch(s0, t1, pr_url="https://github.com/other/repo/pull/3").status_code == 422
    b = patch(s0, t1, pr_url=REPO + "/pull/7/", status="review").json()
    t = next(x for x in b["tickets"] if x["id"] == t1)
    assert t["pr_url"] == REPO + "/pull/7" and t["reviewer_id"] == s1.id  # lowest id, fewest reviews

    patch(s1, t2, take=True, status="doing")
    b = patch(s1, t2, pr_url=REPO + "/pull/8", status="review").json()
    assert next(x for x in b["tickets"] if x["id"] == t2)["reviewer_id"] == s0.id  # s1 wrote it; s0 and s2 have 0 reviews

    r = client.post(f"/api/squads/{sid}/tickets/{t1}/review", headers=auth_header(s2), json={"approve": True})
    assert r.status_code == 403  # not the reviewer
    assert client.post(f"/api/squads/{sid}/tickets/{t1}/review", headers=auth_header(s1),
                       json={"approve": False, "note": "short"}).status_code == 422
    b = client.post(f"/api/squads/{sid}/tickets/{t1}/review", headers=auth_header(s1),
                    json={"approve": False, "note": "Please add a test for empty input"}).json()
    assert next(x for x in b["tickets"] if x["id"] == t1)["status"] == "doing"
    patch(s0, t1, status="review")
    b = client.post(f"/api/squads/{sid}/tickets/{t1}/review", headers=auth_header(s1), json={"approve": True, "note": "LGTM"}).json()
    assert next(x for x in b["tickets"] if x["id"] == t1)["status"] == "done"
    me = {m["user_id"]: m for m in b["member_list"]}
    assert me[s0.id]["tickets_done"] == 1 and me[s1.id]["reviews_done"] == 1
    assert patch(s0, t1, status="doing").status_code == 409  # done is final
    assert b["done"] == 1 and b["total"] == 3


def test_reviewer_rotates(client, auth_header, world):
    s0, s1, s2 = world["s"][:3]
    sid = create(client, auth_header, world).json()["id"]
    board = client.post(f"/api/squads/{sid}/tickets", headers=auth_header(world["mentor"]),
                        json=[{"title": f"Ticket {i}"} for i in range(3)]).json()
    reviewers = []
    for n, t in enumerate(board["tickets"]):
        client.patch(f"/api/squads/{sid}/tickets/{t['id']}", headers=auth_header(s0),
                     json={"take": True, "pr_url": f"{REPO}/pull/{n + 1}", "status": "review"})
        reviewers.append(next(x for x in client.get(f"/api/squads/{sid}", headers=auth_header(s0)).json()["tickets"]
                              if x["id"] == t["id"])["reviewer_id"])
    assert reviewers == [s1.id, s2.id, s1.id]


def test_access(client, auth_header, world):
    sid = create(client, auth_header, world).json()["id"]
    assert client.get(f"/api/squads/{sid}", headers=auth_header(world["outsider"])).status_code == 404
    assert client.get(f"/api/squads/{sid}", headers=auth_header(world["s"][3])).status_code == 404
    assert client.get(f"/api/squads/{sid}", headers=auth_header(world["mentor2"])).status_code == 404
    assert client.get(f"/api/squads/{sid}", headers=auth_header(world["admin"])).status_code == 200
    assert client.post(f"/api/squads/{sid}/tickets", headers=auth_header(world["mentor2"]), json=[{"title": "Hack"}]).status_code == 404
    assert client.post(f"/api/squads/{sid}/tickets", headers=auth_header(world["s"][0]), json=[{"title": "Hack"}]).status_code == 403
    assert [r["id"] for r in client.get("/api/squads", headers=auth_header(world["s"][0])).json()] == [sid]
    assert client.get("/api/squads", headers=auth_header(world["s"][3])).json() == []
    assert client.get("/api/squads", headers=auth_header(world["mentor2"])).json() == []
    assert create(client, auth_header, world).status_code == 201
    r = client.post("/api/squads", headers=auth_header(world["s"][0]),
                    json={"track_slug": "python", "name": "Mine", "repo_url": REPO, "member_ids": [1, 2]})
    assert r.status_code == 403


@pytest.mark.parametrize("members_idx,repo", [([0], REPO), ([0, 0], REPO), ([0, 1], "https://gitlab.com/a/b"),
                                              ([0, 1], REPO + "/tree/dev")])
def test_create_validation(client, auth_header, world, members_idx, repo):
    ids = [world["s"][i].id for i in members_idx]
    assert create(client, auth_header, world, members=ids, repo_url=repo).status_code == 422


def test_members_must_be_enrolled(client, auth_header, world):
    ids = [world["s"][0].id, world["outsider"].id]
    assert create(client, auth_header, world, members=ids).status_code == 422


def test_ai_draft_failures(client, auth_header, world, monkeypatch):
    sid = create(client, auth_header, world).json()["id"]
    assert client.post(f"/api/squads/{sid}/tickets/draft", headers=auth_header(world["mentor"]), json={"week_no": 52}).status_code == 404

    class Down:
        def complete(self, *a, **k):
            raise AIProviderError("down")

    monkeypatch.setattr("app.services.sprints.get_llm", lambda: Down())
    assert client.post(f"/api/squads/{sid}/tickets/draft", headers=auth_header(world["mentor"]), json={"week_no": 1}).status_code == 503

    class Junk:
        def complete(self, *a, **k):
            return '[{"title": "ok title"}, {"title": 5}, "x", {"title": "' + "y" * 200 + '"}]'

    monkeypatch.setattr("app.services.sprints.get_llm", lambda: Junk())
    drafts = client.post(f"/api/squads/{sid}/tickets/draft", headers=auth_header(world["mentor"]), json={"week_no": 1}).json()
    assert drafts == [{"title": "ok title", "body": ""}]


def test_unassign_and_staff_moves(client, auth_header, world):
    s0 = world["s"][0]
    sid = create(client, auth_header, world).json()["id"]
    tid = client.post(f"/api/squads/{sid}/tickets", headers=auth_header(world["mentor"]), json=[{"title": "Do it"}]).json()["tickets"][0]["id"]
    url = f"/api/squads/{sid}/tickets/{tid}"
    assert client.patch(url, headers=auth_header(s0), json={"status": "doing"}).status_code == 403  # take first
    client.patch(url, headers=auth_header(s0), json={"take": True, "status": "doing"})
    t = client.patch(url, headers=auth_header(s0), json={"take": False}).json()["tickets"][0]
    assert t["assignee_id"] is None and t["status"] == "todo"
    assert client.patch(url, headers=auth_header(world["mentor"]), json={"take": True}).status_code == 403
    assert client.patch(f"/api/squads/{sid}/tickets/99999", headers=auth_header(s0), json={"take": True}).status_code == 404
    assert client.post(f"{url}/review", headers=auth_header(world["mentor"]), json={"approve": True}).status_code == 409
