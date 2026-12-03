"""Database models. Schema changes go through Alembic migrations (backend/alembic)."""

from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.db import Base

EMBEDDING_DIM = get_settings().embedding_dim

ROLES = ("student", "mentor", "admin")
ENROLLMENT_STATUSES = ("pending_payment", "active", "completed", "cancelled")
SUBMISSION_STATUSES = ("pending", "approved", "changes_requested")
QUESTION_STATUSES = ("draft", "approved")
LEVELS = ("beginner", "intermediate", "advanced")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(_in("role", ROLES), name="ck_users_role"),
        UniqueConstraint("portfolio_handle", name="uq_users_portfolio_handle"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="student", server_default="student")
    dob: Mapped[date | None] = mapped_column(Date)
    guardian_email: Mapped[str | None] = mapped_column(String(254))
    guardian_consent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # public portfolio at /p/<handle>: off until the student turns it on
    portfolio_handle: Mapped[str | None] = mapped_column(String(30))
    portfolio_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    portfolio_headline: Mapped[str] = mapped_column(String(140), default="", server_default="")
    portfolio_chat: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # "Ask my portfolio"


class Track(Base):
    __tablename__ = "tracks"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    programs: Mapped[list["Program"]] = relationship(back_populates="track", order_by="Program.months")


class Program(Base):
    __tablename__ = "programs"
    __table_args__ = (
        UniqueConstraint("track_id", "months", name="uq_programs_track_months"),
        CheckConstraint("months IN (3, 6)", name="ck_programs_months"),
        CheckConstraint("price_inr >= 0", name="ck_programs_price"),
        CheckConstraint("total_weeks > 0", name="ck_programs_weeks"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    months: Mapped[int] = mapped_column(Integer)
    price_inr: Mapped[int] = mapped_column(Integer)
    total_weeks: Mapped[int] = mapped_column(Integer)

    track: Mapped[Track] = relationship(back_populates="programs")
    tasks: Mapped[list["Task"]] = relationship(back_populates="program", order_by="Task.week_no")


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("program_id", "week_no", name="uq_tasks_program_week"),
        CheckConstraint("week_no > 0", name="ck_tasks_week"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"), index=True)
    week_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    brief: Mapped[str] = mapped_column(Text)
    deliverables: Mapped[str] = mapped_column(Text, default="", server_default="")
    resources: Mapped[str] = mapped_column(Text, default="", server_default="")

    program: Mapped[Program] = relationship(back_populates="tasks")


class TestQuestion(Base):
    __tablename__ = "test_questions"
    __table_args__ = (
        CheckConstraint(_in("status", QUESTION_STATUSES), name="ck_test_questions_status"),
        CheckConstraint("correct_index >= 0", name="ck_test_questions_correct"),
        CheckConstraint("difficulty BETWEEN 1 AND 3", name="ck_test_questions_difficulty"),
    )
    __test__ = False  # not a pytest class

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str]] = mapped_column(JSONB)
    correct_index: Mapped[int] = mapped_column(Integer)
    difficulty: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(16), default="approved", server_default="approved")


class TestAttempt(Base):
    __tablename__ = "test_attempts"
    __table_args__ = (
        CheckConstraint(f"level IS NULL OR {_in('level', LEVELS)}", name="ck_test_attempts_level"),
    )
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    question_ids: Mapped[list[int]] = mapped_column(JSONB)
    answers: Mapped[list[int] | None] = mapped_column(JSONB)
    score: Mapped[int | None] = mapped_column(Integer)
    level: Mapped[str | None] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Enrollment(TimestampMixin, Base):
    __tablename__ = "enrollments"
    __table_args__ = (
        CheckConstraint(_in("status", ENROLLMENT_STATUSES), name="ck_enrollments_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id", ondelete="RESTRICT"), index=True)
    mentor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending_payment", server_default="pending_payment")
    start_date: Mapped[date | None] = mapped_column(Date)
    unlock_all: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    program: Mapped[Program] = relationship()


class Submission(TimestampMixin, Base):
    __tablename__ = "submissions"
    __table_args__ = (
        CheckConstraint(_in("status", SUBMISSION_STATUSES), name="ck_submissions_status"),
        CheckConstraint("score IS NULL OR score BETWEEN 0 AND 10", name="ck_submissions_score"),
        CheckConstraint("url LIKE 'https://%'", name="ck_submissions_https"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollments.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(500))
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending", index=True)
    score: Mapped[int | None] = mapped_column(Integer)
    feedback: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    commit_sha: Mapped[str | None] = mapped_column(String(40))  # set when the viva fetches the repo


class Certificate(Base):
    __tablename__ = "certificates"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", ondelete="CASCADE"), unique=True
    )
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Evidence-backed certificate (F64): what the student did, frozen and signed at issue time.
    evidence: Mapped[dict | None] = mapped_column(JSONB)
    evidence_sha256: Mapped[str | None] = mapped_column(String(64))
    signature: Mapped[str | None] = mapped_column(String(200))  # Ed25519, base64
    signing_key_id: Mapped[str | None] = mapped_column(String(32))


class KnowledgeDoc(TimestampMixin, Base):
    __tablename__ = "knowledge_docs"

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(500), default="", server_default="")


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (UniqueConstraint("doc_id", "chunk_index", name="uq_chunks_doc_index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("knowledge_docs.id", ondelete="CASCADE"), index=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))


class Quiz(Base):
    __tablename__ = "quizzes"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="ck_quizzes_window"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    prize_text: Mapped[str] = mapped_column(String(300), default="", server_default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # No price/fee column on purpose: quizzes are always free to enter (Online Gaming Act 2025).


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"
    __table_args__ = (CheckConstraint("correct_index >= 0", name="ck_quiz_questions_correct"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str]] = mapped_column(JSONB)
    correct_index: Mapped[int] = mapped_column(Integer)


class QuizAttempt(TimestampMixin, Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (
        UniqueConstraint("quiz_id", "user_id", name="uq_quiz_attempts_one_per_user"),
        CheckConstraint("time_taken_ms >= 0", name="ck_quiz_attempts_time"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    answers: Mapped[list[int]] = mapped_column(JSONB)
    score: Mapped[int] = mapped_column(Integer)
    time_taken_ms: Mapped[int] = mapped_column(Integer)


class AIMessage(TimestampMixin, Base):
    __tablename__ = "ai_messages"
    __table_args__ = (CheckConstraint("role IN ('user', 'assistant')", name="ck_ai_messages_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)


class AuditLog(TimestampMixin, Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[int | None] = mapped_column(Integer)


RESOURCE_KINDS = ("video", "cheat_sheet", "pdf", "practice", "link")


class Resource(TimestampMixin, Base):
    """A study link for a track (and optionally a week). Links only: no file uploads."""

    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint(_in("kind", RESOURCE_KINDS), name="ck_resources_kind"),
        CheckConstraint("url LIKE 'https://%'", name="ck_resources_https"),
        CheckConstraint("week_no IS NULL OR week_no > 0", name="ck_resources_week"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    week_no: Mapped[int | None] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    minutes: Mapped[int | None] = mapped_column(Integer)
    pages: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    knowledge_doc_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_docs.id", ondelete="SET NULL"))


class ResourceProgress(Base):
    __tablename__ = "resource_progress"
    __table_args__ = (UniqueConstraint("user_id", "resource_id", name="uq_resource_progress"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"), index=True)
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


NOTIFICATION_KINDS = (
    "program_started", "week_unlocked", "feedback_received", "changes_requested",
    "certificate_ready", "quiz_published", "forum_answer", "live_class",
)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(_in("kind", NOTIFICATION_KINDS), name="ck_notifications_kind"),
        UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_dedupe"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    link: Mapped[str] = mapped_column(String(300), default="", server_default="")  # in-app path, e.g. /tasks/12
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", index=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(120))  # stops the same notice being sent twice


class Concept(TimestampMixin, Base):
    """A Concept Lab lesson: a 3D model plus numbered steps (each step can point at a spot on the model)."""

    __tablename__ = "concepts"
    __table_args__ = (
        CheckConstraint("minutes > 0", name="ck_concepts_minutes"),
        CheckConstraint("model_url LIKE '/models/%' OR model_url LIKE 'https://%'", name="ck_concepts_model_url"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    week_no: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    minutes: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    model_url: Mapped[str] = mapped_column(String(300))
    steps: Mapped[list[dict]] = mapped_column(JSONB)  # [{title, text, position: "x y z" metres or null}]
    supports_ar: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    supports_vr: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


VIVA_STATUSES = ("open", "answered", "unsupported", "failed")
AI_USE_LEVELS = ("none", "some", "most")


class Viva(Base):
    """Own-your-code viva (F63) for one submission, plus the student's AI-use statement (F71)."""

    __tablename__ = "vivas"
    __table_args__ = (
        CheckConstraint(_in("status", VIVA_STATUSES), name="ck_vivas_status"),
        CheckConstraint(f"ai_use IS NULL OR {_in('ai_use', AI_USE_LEVELS)}", name="ck_vivas_ai_use"),
        CheckConstraint("ai_score IS NULL OR ai_score BETWEEN 0 AND 10", name="ck_vivas_score"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text, default="", server_default="")  # why unsupported/failed
    repo: Mapped[str | None] = mapped_column(String(200))
    commit_sha: Mapped[str | None] = mapped_column(String(40))
    questions: Mapped[list[dict]] = mapped_column(JSONB, default=list)  # [{path, start_line, code, question}]
    answers: Mapped[list[str] | None] = mapped_column(JSONB)
    ai_use: Mapped[str | None] = mapped_column(String(8))
    ai_use_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    ai_score: Mapped[int | None] = mapped_column(Integer)  # draft for the mentor; never a final grade
    ai_feedback: Mapped[str] = mapped_column(Text, default="", server_default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


RATING_KINDS = ("task", "resource")


class Rating(TimestampMixin, Base):
    """A student's 1-5 rating of a weekly task or a resource (one per student per item)."""

    __tablename__ = "ratings"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "target_id", name="uq_ratings_user_target"),
        CheckConstraint(_in("kind", RATING_KINDS), name="ck_ratings_kind"),
        CheckConstraint("stars BETWEEN 1 AND 5", name="ck_ratings_stars"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    stars: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(String(300), default="", server_default="")


class ForumQuestion(TimestampMixin, Base):
    __tablename__ = "forum_questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    week_no: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(Text)
    accepted_answer_id: Mapped[int | None] = mapped_column(Integer)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class ForumAnswer(TimestampMixin, Base):
    __tablename__ = "forum_answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("forum_questions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(Text)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class ForumVote(Base):
    __tablename__ = "forum_votes"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "target_id", name="uq_forum_votes_user_target"),
        CheckConstraint("kind IN ('question', 'answer')", name="ck_forum_votes_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    target_id: Mapped[int] = mapped_column(Integer, index=True)


class LiveClass(TimestampMixin, Base):
    """A scheduled live session. We store only a join link (Meet, Zoom, Jitsi); no video hosting."""

    __tablename__ = "live_classes"
    __table_args__ = (
        CheckConstraint("join_url LIKE 'https://%'", name="ck_live_classes_https"),
        CheckConstraint("minutes BETWEEN 15 AND 240", name="ck_live_classes_minutes"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    minutes: Mapped[int] = mapped_column(Integer, default=60, server_default="60")
    join_url: Mapped[str] = mapped_column(String(500))
    host_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_cancelled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class PushSubscription(TimestampMixin, Base):
    """A browser's Web Push endpoint for one user (free, via VAPID keys)."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))


TICKET_STATUSES = ("todo", "doing", "review", "done")


class Squad(TimestampMixin, Base):
    """A virtual company team of 2-4 students working in one GitHub repo for a sprint."""

    __tablename__ = "squads"

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    goal: Mapped[str] = mapped_column(Text, default="", server_default="")
    repo_url: Mapped[str] = mapped_column(String(300))
    mentor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    ends_on: Mapped[date | None] = mapped_column(Date)


class SquadMember(Base):
    __tablename__ = "squad_members"
    __table_args__ = (UniqueConstraint("squad_id", "user_id", name="uq_squad_members"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class SprintTicket(TimestampMixin, Base):
    __tablename__ = "sprint_tickets"
    __table_args__ = (
        CheckConstraint(_in("status", TICKET_STATUSES), name="ck_sprint_tickets_status"),
        CheckConstraint("pr_url IS NULL OR pr_url LIKE 'https://github.com/%'", name="ck_sprint_tickets_pr"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(String(10), default="todo", server_default="todo")
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    pr_url: Mapped[str | None] = mapped_column(String(300))
    review_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FairnessCheck(TimestampMixin, Base):
    """A silent, blind second review of a sample of mentor reviews (grading fairness).

    The second score never changes the student's result; it only measures how consistent mentors are.
    """

    __tablename__ = "fairness_checks"
    __table_args__ = (
        CheckConstraint("first_score BETWEEN 0 AND 10", name="ck_fairness_first"),
        CheckConstraint("second_score IS NULL OR second_score BETWEEN 0 AND 10", name="ck_fairness_second"),
        CheckConstraint("first_mentor_id <> second_mentor_id", name="ck_fairness_two_people"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"), unique=True)
    first_mentor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    first_score: Mapped[int] = mapped_column(Integer)
    second_mentor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    second_score: Mapped[int | None] = mapped_column(Integer)
    second_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectMap(TimestampMixin, Base):
    """The architecture model of a submitted repository (layers and links), built from its file list."""

    __tablename__ = "project_maps"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"), unique=True)
    repo: Mapped[str] = mapped_column(String(200))
    commit_sha: Mapped[str] = mapped_column(String(40))
    model: Mapped[dict] = mapped_column(JSONB)


class TaskSwap(TimestampMixin, Base):
    """A mentor-approved alternative for one week of one student's program (adaptive tasks).

    The submission still belongs to the original task, so progress, certificates and evidence
    keep working; only the brief the student sees changes.
    """

    __tablename__ = "task_swaps"
    __table_args__ = (UniqueConstraint("enrollment_id", "task_id", name="uq_task_swaps_enrollment_task"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollments.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    brief: Mapped[str] = mapped_column(Text)
    deliverables: Mapped[str] = mapped_column(Text, default="", server_default="")
    reason: Mapped[str] = mapped_column(String(300), default="", server_default="")
    skill: Mapped[str] = mapped_column(String(60), default="", server_default="")
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
