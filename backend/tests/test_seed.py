from sqlalchemy import func, select

from app.models import Program, Quiz, QuizQuestion, Task, TestQuestion, Track, User
from app.seed import DEMO_USERS, run_seed
from app.seed_data import FREE_QUIZ, TRACKS

LAUNCH_SLUGS = {
    "full-stack-web", "python", "data-science-ml", "devops-cloud",
    "generative-ai", "cybersecurity", "data-analytics-sql",
}


def count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where))


def test_seed_data_is_well_formed():
    assert {t["slug"] for t in TRACKS} == LAUNCH_SLUGS
    for track in TRACKS:
        assert len(track["tasks"]) == 24, track["slug"]
        assert len(track["questions"]) >= 20, track["slug"]
        texts = [q[0] for q in track["questions"]]
        assert len(texts) == len(set(texts)), f"duplicate question in {track['slug']}"
        for text, options, correct, difficulty in track["questions"]:
            assert len(options) == 4 and len(set(options)) == 4, text
            assert 0 <= correct < 4 and difficulty in (1, 2, 3), text
    for text, options, correct in FREE_QUIZ["questions"]:
        assert len(options) == 4 and 0 <= correct < 4, text


def test_seed_creates_launch_content(db):
    run_seed(db, env="test")
    assert set(db.scalars(select(Track.slug))) == LAUNCH_SLUGS
    programs = db.scalars(select(Program)).all()
    assert len(programs) == 14
    assert {(p.months, p.price_inr, p.total_weeks) for p in programs} == {(3, 499, 12), (6, 999, 24)}
    for p in programs:
        weeks = sorted(db.scalars(select(Task.week_no).where(Task.program_id == p.id)))
        assert weeks == list(range(1, p.total_weeks + 1))
    assert count(db, TestQuestion) >= 7 * 20


def test_seed_free_quiz_is_open_and_free(db):
    run_seed(db, env="test")
    quiz = db.scalar(select(Quiz).where(Quiz.title == FREE_QUIZ["title"]))
    assert quiz.is_published and quiz.ends_at > quiz.starts_at
    assert count(db, QuizQuestion, QuizQuestion.quiz_id == quiz.id) == len(FREE_QUIZ["questions"])


def test_seed_is_idempotent(db):
    first = run_seed(db, env="test")
    totals = [count(db, m) for m in (Track, Program, Task, TestQuestion, Quiz, QuizQuestion, User)]
    second = run_seed(db, env="test")
    assert first.added and second.added == {}
    assert totals == [count(db, m) for m in (Track, Program, Task, TestQuestion, Quiz, QuizQuestion, User)]


def test_seed_fills_in_missing_rows_only(db):
    run_seed(db, env="test")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    task = db.scalar(select(Task).where(Task.program_id == program.id, Task.week_no == 5))
    task.title = "Edited by admin"
    db.delete(db.scalar(select(Task).where(Task.program_id == program.id, Task.week_no == 6)))
    db.flush()
    report = run_seed(db, env="test")
    assert report.added == {"tasks": 1}
    db.refresh(task)
    assert task.title == "Edited by admin"  # admin edits are kept


def test_demo_users_only_in_dev_and_test(db):
    run_seed(db, env="production")
    assert count(db, User) == 0
    run_seed(db, env="dev")
    roles = dict(db.execute(select(User.email, User.role)).all())
    assert roles == {email: role for _, email, role in DEMO_USERS}


def test_demo_users_can_log_in(client, db, monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", "Demo@Pass1")
    run_seed(db, env="test")
    r = client.post("/api/auth/login", json={"email": "mentor@internforge.dev", "password": "Demo@Pass1"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "mentor"
