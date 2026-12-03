from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.routers.project_map as PM
from app.models import Enrollment, Program, ProjectMap, Submission, Task, Track
from app.services.architecture import build_model, classify
from app.services.repo import RepoError

SHA = "c" * 40
PATHS = ["src/pages/Home.tsx", "src/components/Nav.tsx", "api/routes/users.js", "api/services/mail.js",
         "api/models/user.js", "migrations/001.sql", "tests/test_api.py", "Dockerfile", ".github/workflows/ci.yml",
         "README.md", "notebooks/eda.ipynb"]


@pytest.mark.parametrize("path,layer", [
    ("src/components/Button.jsx", "ui"), ("templates/index.html", "ui"), ("app/routers/auth.py", "api"),
    ("server.js", "api"), ("app/services/pay.py", "logic"), ("utils/strings.py", "logic"), ("app/models.py", "data"),
    ("db/schema.sql", "data"), ("tests/test_x.py", "tests"), ("src/App.test.tsx", "tests"), ("Dockerfile", "infra"),
    (".github/workflows/ci.yml", "infra"), ("infra/main.tf", "infra"), ("eda.ipynb", "analysis"),
    ("README.md", None), ("logo.png", None),
])
def test_classify(path, layer):
    assert classify(path) == layer


def test_build_model_layers_links_stack():
    m = build_model(PATHS)
    keys = [layer["key"] for layer in m["layers"]]
    assert keys == ["ui", "api", "logic", "data", "analysis", "tests", "infra"]
    assert {"from": "ui", "to": "api"} in m["links"] and {"from": "logic", "to": "data"} in m["links"]
    assert {"from": "tests", "to": "ui"} in m["links"]
    assert {"Python", "TypeScript", "React", "SQL database", "Docker", "GitHub Actions", "Jupyter"} <= set(m["stack"])
    assert m["files"] == len(PATHS)
    assert build_model(["README.md"])["layers"] == []


@pytest.fixture
def world(db, make_user, monkeypatch):
    from app.seed import run_seed

    run_seed(db, env="production")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    student, mentor = make_user("s@x.com"), make_user("m@x.com", "mentor")
    e = Enrollment(user_id=student.id, program_id=program.id, status="active", mentor_id=mentor.id, start_date=date.today())
    db.add(e)
    db.flush()
    task = db.scalar(select(Task).where(Task.program_id == program.id, Task.week_no == 1))
    sub = Submission(enrollment_id=e.id, task_id=task.id, url="https://github.com/priya/app")
    site = Submission(enrollment_id=e.id, task_id=task.id, url="https://priya.netlify.app")
    db.add_all([sub, site])
    db.flush()
    calls = []
    monkeypatch.setattr(PM, "fetch_repo_tree", lambda ref: calls.append(ref) or (SHA, PATHS))
    return {"student": student, "mentor": mentor, "other": make_user("o@x.com"), "sub": sub, "site": site, "calls": calls, "task": task}


def test_build_cache_and_view(client, auth_header, world, db):
    url = f"/api/submissions/{world['sub'].id}/architecture"
    assert client.get(url, headers=auth_header(world["student"])).status_code == 404
    body = client.post(url, headers=auth_header(world["student"])).json()
    assert body["repo"] == "priya/app" and body["commit_sha"] == SHA and body["task_title"] == world["task"].title
    assert len(body["layers"]) == 7 and body["layers"][0]["files"] == ["src/components/Nav.tsx", "src/pages/Home.tsx"]
    client.post(url, headers=auth_header(world["student"]))
    assert len(world["calls"]) == 1  # cached for 10 minutes
    m = db.scalar(select(ProjectMap))
    m.created_at = datetime.now(timezone.utc) - timedelta(minutes=11)
    db.flush()
    client.post(url, headers=auth_header(world["student"]))
    assert len(world["calls"]) == 2
    assert client.get(url, headers=auth_header(world["mentor"])).json()["repo"] == "priya/app"


def test_access_and_errors(client, auth_header, world, monkeypatch):
    url = f"/api/submissions/{world['sub'].id}/architecture"
    assert client.post(url, headers=auth_header(world["other"])).status_code == 404
    assert client.get(url, headers=auth_header(world["other"])).status_code == 404
    assert client.post(f"/api/submissions/{world['site'].id}/architecture", headers=auth_header(world["student"])).status_code == 422

    def private(ref):
        raise RepoError("We could not find this repository. Is it public?")

    monkeypatch.setattr(PM, "fetch_repo_tree", private)
    r = client.post(url, headers=auth_header(world["student"]))
    assert r.status_code == 409 and "public" in r.json()["detail"]

    def busy(ref):
        raise RepoError("GitHub is busy right now.", retry=True)

    monkeypatch.setattr(PM, "fetch_repo_tree", busy)
    assert client.post(url, headers=auth_header(world["student"])).status_code == 503
    monkeypatch.setattr(PM, "fetch_repo_tree", lambda ref: (SHA, ["README.md"]))
    assert client.post(url, headers=auth_header(world["student"])).status_code == 422


def test_fetch_repo_tree_skips_vendor_dirs():
    import httpx

    from app.services.repo import RepoRef, fetch_repo_tree

    def handler(req):
        if req.url.path.endswith("/commits/main"):
            return httpx.Response(200, json={"sha": SHA})
        if "/git/trees/" in req.url.path:
            return httpx.Response(200, json={"tree": [{"type": "blob", "path": "src/a.py"}, {"type": "tree", "path": "src"},
                                                      {"type": "blob", "path": "node_modules/x/index.js"}]})
        return httpx.Response(200, json={"default_branch": "main"})

    sha, paths = fetch_repo_tree(RepoRef("p", "r", None), client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert sha == SHA and paths == ["src/a.py"]
