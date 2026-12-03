from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.models import (
    EMBEDDING_DIM,
    Certificate,
    Enrollment,
    KnowledgeChunk,
    KnowledgeDoc,
    Program,
    Quiz,
    QuizAttempt,
    Submission,
    Task,
    Track,
    User,
)
from tests.conftest import alembic_config

ALL_TABLES = {
    "resources", "resource_progress", "notifications", "concepts", "vivas", "ratings", "forum_questions", "forum_answers", "forum_votes", "live_classes", "push_subscriptions", "squads", "squad_members", "sprint_tickets", "fairness_checks", "project_maps", "task_swaps",
    "users", "tracks", "programs", "tasks", "test_questions", "test_attempts", "enrollments",
    "submissions", "certificates", "knowledge_docs", "knowledge_chunks", "quizzes",
    "quiz_questions", "quiz_attempts", "ai_messages", "audit_logs",
}


def new_user(db, email="a@example.com", role="student"):
    user = User(name="Asha", email=email, password_hash="x", role=role)
    db.add(user)
    db.flush()
    return user


def make_program(db, slug="python", months=3):
    track = Track(slug=slug, title="Python")
    db.add(track)
    db.flush()
    program = Program(track_id=track.id, months=months, price_inr=499, total_weeks=12)
    db.add(program)
    db.flush()
    return track, program


def expect_integrity_error(db, obj):
    db.add(obj)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_migration_creates_every_table_and_vector_extension(migrated_engine):
    tables = set(inspect(migrated_engine).get_table_names())
    assert ALL_TABLES <= tables
    with migrated_engine.connect() as conn:
        assert conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar() == 1


def test_migration_downgrades_and_upgrades_cleanly(migrated_engine):
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    assert not ALL_TABLES & set(inspect(migrated_engine).get_table_names())
    command.upgrade(cfg, "head")
    assert ALL_TABLES <= set(inspect(migrated_engine).get_table_names())


def test_models_match_migrations(migrated_engine):
    """Fails if a model changed without a new Alembic migration."""
    command.check(alembic_config())


def test_email_is_unique(db):
    new_user(db)
    expect_integrity_error(db, User(name="B", email="a@example.com", password_hash="x"))


def test_role_must_be_known(db):
    expect_integrity_error(db, User(name="B", email="b@example.com", password_hash="x", role="owner"))


def test_new_user_defaults(db):
    user = new_user(db)
    db.refresh(user)
    assert user.role == "student" and user.is_active and not user.guardian_consent
    assert user.created_at is not None


def test_one_program_per_track_and_duration(db):
    track, _ = make_program(db)
    expect_integrity_error(db, Program(track_id=track.id, months=3, price_inr=499, total_weeks=12))


def test_program_months_only_3_or_6(db):
    track = Track(slug="web", title="Web")
    db.add(track)
    db.flush()
    expect_integrity_error(db, Program(track_id=track.id, months=4, price_inr=499, total_weeks=16))


def test_one_task_per_week(db):
    _, program = make_program(db)
    db.add(Task(program_id=program.id, week_no=1, title="T1", brief="b"))
    db.flush()
    expect_integrity_error(db, Task(program_id=program.id, week_no=1, title="T1 again", brief="b"))


def test_relationships_order_programs_and_tasks(db):
    track, p3 = make_program(db)
    db.add(Program(track_id=track.id, months=6, price_inr=999, total_weeks=24))
    db.add_all([Task(program_id=p3.id, week_no=w, title=f"W{w}", brief="b") for w in (2, 1)])
    db.flush()
    db.expire_all()
    assert [p.months for p in db.get(Track, track.id).programs] == [3, 6]
    assert [t.week_no for t in db.get(Program, p3.id).tasks] == [1, 2]


def _submission_setup(db):
    user = new_user(db)
    _, program = make_program(db)
    task = Task(program_id=program.id, week_no=1, title="T", brief="b")
    enrollment = Enrollment(user_id=user.id, program_id=program.id)
    db.add_all([task, enrollment])
    db.flush()
    return enrollment, task


def test_enrollment_starts_pending_payment(db):
    enrollment, _ = _submission_setup(db)
    db.refresh(enrollment)
    assert enrollment.status == "pending_payment" and not enrollment.unlock_all


def test_submission_url_must_be_https(db):
    enrollment, task = _submission_setup(db)
    expect_integrity_error(
        db, Submission(enrollment_id=enrollment.id, task_id=task.id, url="http://github.com/x")
    )


def test_submission_score_between_0_and_10(db):
    enrollment, task = _submission_setup(db)
    expect_integrity_error(
        db, Submission(enrollment_id=enrollment.id, task_id=task.id, url="https://github.com/x", score=11)
    )


def test_one_certificate_per_enrollment_and_unique_code(db):
    enrollment, _ = _submission_setup(db)
    db.add(Certificate(code="IF-AAAA", enrollment_id=enrollment.id))
    db.flush()
    expect_integrity_error(db, Certificate(code="IF-BBBB", enrollment_id=enrollment.id))


def test_quiz_one_attempt_per_user(db):
    user = new_user(db)
    now = datetime.now(timezone.utc)
    quiz = Quiz(title="Q", starts_at=now, ends_at=now + timedelta(hours=1))
    db.add(quiz)
    db.flush()
    db.add(QuizAttempt(quiz_id=quiz.id, user_id=user.id, answers=[0], score=1, time_taken_ms=1000))
    db.flush()
    expect_integrity_error(
        db, QuizAttempt(quiz_id=quiz.id, user_id=user.id, answers=[1], score=0, time_taken_ms=900)
    )


def test_quiz_has_no_fee_column(migrated_engine):
    columns = {c["name"] for c in inspect(migrated_engine).get_columns("quizzes")}
    assert not {"price", "price_inr", "fee", "entry_fee"} & columns


def test_quiz_must_end_after_it_starts(db):
    now = datetime.now(timezone.utc)
    expect_integrity_error(db, Quiz(title="Bad", starts_at=now, ends_at=now))


def test_vector_search_finds_nearest_chunk(db):
    track = Track(slug="genai", title="GenAI")
    db.add(track)
    db.flush()
    doc = KnowledgeDoc(track_id=track.id, title="Auth notes")
    db.add(doc)
    db.flush()

    def vec(i):
        v = [0.0] * EMBEDDING_DIM
        v[i] = 1.0
        return v

    db.add_all([
        KnowledgeChunk(doc_id=doc.id, track_id=track.id, chunk_index=0, content="jwt", embedding=vec(0)),
        KnowledgeChunk(doc_id=doc.id, track_id=track.id, chunk_index=1, content="csv", embedding=vec(1)),
    ])
    db.flush()
    nearest = db.scalars(
        select(KnowledgeChunk).order_by(KnowledgeChunk.embedding.cosine_distance(vec(1))).limit(1)
    ).one()
    assert nearest.content == "csv"
