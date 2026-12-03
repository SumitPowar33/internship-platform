import random
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

import app.routers.viva as viva_router
from app.models import Enrollment, Program, Submission, Task, Track, Viva
from app.seed import run_seed
from app.services import repo as R
from app.services.ai import AIProviderError
from app.services.viva import grade_answers, write_questions

SHA = "a" * 40
CODE = {
    "game.py": (
        "import random\n\n"
        "def play_round(secret, guess):\n"
        "    if guess is None:\n"
        "        return 'Please enter a number'\n"
        "    if guess < secret:\n"
        "        return 'Too low'\n"
        "    if guess > secret:\n"
        "        return 'Too high'\n"
        "    return 'Correct!'\n"
    ),
    "scores.py": (
        "import json\n\n"
        "def save_score(path, name, score):\n"
        "    data = load_scores(path)\n"
        "    data[name] = max(score, data.get(name, 0))\n"
        "    with open(path, 'w') as f:\n"
        "        json.dump(data, f)\n"
    ),
    "web/app.js": (
        "function renderBoard(scores) {\n"
        "  const rows = Object.entries(scores)\n"
        "  rows.sort((a, b) => b[1] - a[1])\n"
        "  return rows.map(([n, s]) => `${n}: ${s}`).join('\\n')\n"
        "}\n"
    ),
}


# ---------- links and snippets ----------

@pytest.mark.parametrize("url,expected", [
    ("https://github.com/priya/game", ("priya", "game", None)),
    ("https://github.com/priya/game.git", ("priya", "game", None)),
    ("https://www.github.com/priya/game/tree/dev", ("priya", "game", "dev")),
    ("https://github.com/priya/game/", ("priya", "game", None)),
])
def test_parse_github_url(url, expected):
    ref = R.parse_github_url(url)
    assert (ref.owner, ref.name, ref.branch) == expected


@pytest.mark.parametrize("url", [
    "http://github.com/priya/game", "https://gitlab.com/priya/game", "https://github.com/priya",
    "https://github.com.evil.com/priya/game", "https://github.com/priya/game/blob/main/x.py",
    "https://example.com", "https://github.com/../../etc/passwd",
])
def test_parse_github_url_rejects_others(url):
    assert R.parse_github_url(url) is None


def test_pick_snippets_from_different_files():
    snippets = R.pick_snippets(CODE, 3, random.Random(1))
    assert len(snippets) == 3 and len({s.path for s in snippets}) == 3
    assert all(s.start_line >= 1 and s.code.strip() for s in snippets)


def test_skips_vendor_and_tiny_files():
    assert not R._is_code("node_modules/x/index.js", 500)
    assert not R._is_code("app.min.js", 500)
    assert not R._is_code("main.py", 10)
    assert R._is_code("src/main.py", 500)


# ---------- GitHub reader (fake transport, no network) ----------

def fake_github(handler_extra=None):
    def handler(req: httpx.Request):
        assert req.url.host in ("api.github.com", "raw.githubusercontent.com")
        path = req.url.path
        if path == "/repos/priya/game":
            return httpx.Response(200, json={"default_branch": "main"})
        if path == "/repos/priya/game/commits/main":
            return httpx.Response(200, json={"sha": SHA})
        if path == f"/repos/priya/game/git/trees/{SHA}":
            tree = [{"type": "blob", "path": p, "size": len(c)} for p, c in CODE.items()]
            tree.append({"type": "blob", "path": "node_modules/big.js", "size": 900})
            return httpx.Response(200, json={"tree": tree})
        if req.url.host == "raw.githubusercontent.com":
            name = path.split(f"/{SHA}/", 1)[1]
            return httpx.Response(200, content=CODE[name].encode())
        return (handler_extra or (lambda r: httpx.Response(404)))(req)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_repo_code_reads_files_at_a_commit():
    sha, files = R.fetch_repo_code(R.RepoRef("priya", "game", None), client=fake_github())
    assert sha == SHA and set(files) == set(CODE)


@pytest.mark.parametrize("code,msg", [(404, "public"), (403, "busy"), (500, "error")])
def test_fetch_repo_errors_are_friendly(code, msg):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(code)))
    with pytest.raises(R.RepoError, match=msg):
        R.fetch_repo_code(R.RepoRef("priya", "game", None), client=client)


def test_fetch_repo_without_code():
    def handler(req):
        if req.url.path.endswith("/commits/main"):
            return httpx.Response(200, json={"sha": SHA})
        if "/git/trees/" in req.url.path:
            return httpx.Response(200, json={"tree": [{"type": "blob", "path": "README.md", "size": 400}]})
        return httpx.Response(200, json={"default_branch": "main"})

    with pytest.raises(R.RepoError, match="code files"):
        R.fetch_repo_code(R.RepoRef("priya", "game", None), client=httpx.Client(transport=httpx.MockTransport(handler)))


# ---------- questions and grading (mock AI) ----------

def test_questions_name_the_real_function():
    snippets = R.pick_snippets({"game.py": CODE["game.py"]}, 1, random.Random(0))
    q = write_questions(snippets)[0]
    assert "play_round" in q["question"] and q["path"] == "game.py"


def test_grading_rewards_specific_answers():
    qs = write_questions(R.pick_snippets({"game.py": CODE["game.py"]}, 1, random.Random(0)))
    good = grade_answers(qs, ["play_round compares guess with secret: if guess is None it asks for a number, "
                              "if guess is lower than secret it returns Too low, higher returns Too high, "
                              "otherwise Correct. Empty input gives the Please enter a number message."])
    vague = grade_answers(qs, ["It is a function that does the game logic."])
    assert good.score >= 7 and vague.score <= 3 and good.feedback


def test_grade_survives_bad_model_output(monkeypatch):
    class Bad:
        def complete(self, *a, **k):
            return "no json"

    monkeypatch.setattr("app.services.viva.get_llm", lambda: Bad())
    grade = grade_answers([{"code": "x = 1", "question": "q?"}], ["a"])
    assert grade.score == 0 and "judge them yourself" in grade.feedback


def test_bad_question_output_falls_back_to_safe_question(monkeypatch):
    class Bad:
        def complete(self, *a, **k):
            return '["ok"]'

    monkeypatch.setattr("app.services.viva.get_llm", lambda: Bad())
    q = write_questions([R.Snippet("a.py", 3, "def f():\n    return 1\n    pass")])[0]
    assert "a.py" in q["question"] and "line 3" in q["question"]


# ---------- API ----------

@pytest.fixture
def world(db, client, make_user, auth_header, monkeypatch):
    run_seed(db, env="production")
    student, other = make_user("s@x.com"), make_user("o@x.com")
    mentor, other_mentor = make_user("m@x.com", "mentor"), make_user("m2@x.com", "mentor")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    e = Enrollment(user_id=student.id, program_id=program.id, status="active", mentor_id=mentor.id,
                   start_date=datetime.now(timezone.utc).date(), unlock_all=True)
    db.add(e)
    db.flush()
    task = db.scalar(select(Task).where(Task.program_id == program.id, Task.week_no == 1))
    monkeypatch.setattr(viva_router, "fetch_repo_code", lambda ref: (SHA, CODE))
    return {"student": student, "other": other, "mentor": mentor, "other_mentor": other_mentor, "task": task, "e": e}


def submit(client, auth_header, w, url="https://github.com/priya/game"):
    r = client.post(f"/api/tasks/{w['task'].id}/submissions", headers=auth_header(w["student"]), json={"url": url})
    assert r.status_code == 201
    return r.json()["id"]


def start(client, auth_header, who, sid):
    return client.post(f"/api/submissions/{sid}/viva/start", headers=auth_header(who))


def answer(client, auth_header, who, sid, answers, ai_use="some"):
    return client.post(f"/api/submissions/{sid}/viva/answer", headers=auth_header(who),
                       json={"answers": answers, "ai_use": ai_use, "ai_use_note": "Asked AI to explain json.dump"})


def test_full_viva_flow_and_mentor_sees_draft(client, auth_header, world, db):
    sid = submit(client, auth_header, world)
    v = start(client, auth_header, world["student"], sid).json()
    assert v["status"] == "open" and len(v["questions"]) == 3 and v["commit_sha"] == SHA
    assert v["ai_score"] is None
    assert db.get(Submission, sid).commit_sha == SHA
    again = start(client, auth_header, world["student"], sid).json()
    assert [q["question"] for q in again["questions"]] == [q["question"] for q in v["questions"]]  # no re-roll

    done = answer(client, auth_header, world["student"], sid, ["It compares guess and secret values."] * 3).json()
    assert done["status"] == "answered" and done["ai_use"] == "some" and done["ai_score"] is None  # hidden from student

    staff = client.get(f"/api/submissions/{sid}/viva", headers=auth_header(world["mentor"])).json()
    assert isinstance(staff["ai_score"], int) and staff["ai_feedback"]
    queue = client.get("/api/mentor/queue", headers=auth_header(world["mentor"])).json()
    assert queue[0]["viva_status"] == "answered" and queue[0]["ai_use"] == "some"
    assert isinstance(queue[0]["viva_ai_score"], int)
    assert db.get(Submission, sid).status == "pending"  # the AI never approves


def test_one_attempt_and_time_limit(client, auth_header, world, db):
    sid = submit(client, auth_header, world)
    start(client, auth_header, world["student"], sid)
    v = db.scalar(select(Viva).where(Viva.submission_id == sid))
    v.started_at = datetime.now(timezone.utc) - timedelta(minutes=17)
    db.flush()
    assert answer(client, auth_header, world["student"], sid, ["a", "b", "c"]).status_code == 409
    v.started_at = datetime.now(timezone.utc)
    db.flush()
    assert answer(client, auth_header, world["student"], sid, ["a", "b", "c"]).status_code == 200
    assert answer(client, auth_header, world["student"], sid, ["a", "b", "c"]).status_code == 409


@pytest.mark.parametrize("answers", [["only one"], ["x" * 1501, "b", "c"]])
def test_answer_validation(client, auth_header, world, answers):
    sid = submit(client, auth_header, world)
    start(client, auth_header, world["student"], sid)
    assert answer(client, auth_header, world["student"], sid, answers).status_code == 422


def test_ai_use_must_be_stated(client, auth_header, world):
    sid = submit(client, auth_header, world)
    start(client, auth_header, world["student"], sid)
    r = client.post(f"/api/submissions/{sid}/viva/answer", headers=auth_header(world["student"]),
                    json={"answers": ["a", "b", "c"]})
    assert r.status_code == 422


def test_non_github_link_is_unsupported(client, auth_header, world):
    sid = submit(client, auth_header, world, url="https://my-game.netlify.app")
    v = start(client, auth_header, world["student"], sid).json()
    assert v["status"] == "unsupported" and "GitHub" in v["note"]
    assert answer(client, auth_header, world["student"], sid, ["a"]).status_code == 409


def test_github_failure_can_be_retried(client, auth_header, world, monkeypatch):
    sid = submit(client, auth_header, world)

    def down(ref):
        raise R.RepoError("GitHub could not be reached. Try again in a few minutes.")

    monkeypatch.setattr(viva_router, "fetch_repo_code", down)
    v = start(client, auth_header, world["student"], sid).json()
    assert v["status"] == "failed" and "GitHub" in v["note"]
    monkeypatch.setattr(viva_router, "fetch_repo_code", lambda ref: (SHA, CODE))
    assert start(client, auth_header, world["student"], sid).json()["status"] == "open"


def test_ai_outage_at_question_time_and_grading(client, auth_header, world, monkeypatch):
    sid = submit(client, auth_header, world)

    class Down:
        def complete(self, *a, **k):
            raise AIProviderError("down")

    monkeypatch.setattr("app.services.viva.get_llm", lambda: Down())
    assert start(client, auth_header, world["student"], sid).json()["status"] == "failed"
    monkeypatch.undo()
    monkeypatch.setattr(viva_router, "fetch_repo_code", lambda ref: (SHA, CODE))
    assert start(client, auth_header, world["student"], sid).json()["status"] == "open"
    monkeypatch.setattr("app.services.viva.get_llm", lambda: Down())
    done = answer(client, auth_header, world["student"], sid, ["a", "b", "c"]).json()
    assert done["status"] == "answered"


def test_access_rules(client, auth_header, world):
    sid = submit(client, auth_header, world)
    start(client, auth_header, world["student"], sid)
    url = f"/api/submissions/{sid}/viva"
    assert client.get(url, headers=auth_header(world["other"])).status_code == 404
    assert client.get(url, headers=auth_header(world["other_mentor"])).status_code == 404
    assert start(client, auth_header, world["other"], sid).status_code == 404
    assert start(client, auth_header, world["mentor"], sid).status_code == 403
    assert client.get("/api/submissions/999999/viva", headers=auth_header(world["student"])).status_code == 404


def test_viva_only_while_waiting_for_review(client, auth_header, world, db):
    sid = submit(client, auth_header, world)
    db.get(Submission, sid).status = "approved"
    db.flush()
    assert start(client, auth_header, world["student"], sid).status_code == 409


def test_no_viva_yet(client, auth_header, world):
    sid = submit(client, auth_header, world)
    assert client.get(f"/api/submissions/{sid}/viva", headers=auth_header(world["student"])).status_code == 404
