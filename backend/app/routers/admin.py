"""Admin API: stats, users, enrolments, and content (tracks, programs, tasks, questions, quizzes).

Every endpoint needs the admin role, and every change is written to the audit log.
"""

import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import (
    Certificate,
    Enrollment,
    Program,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    Submission,
    Task,
    TestQuestion,
    Track,
    User,
)
from app.routers.learning import enrollment_out
from app.schemas.auth import UserOut
from app.schemas.learning import EnrollmentOut
from app.security import hash_password
from app.services.audit import audit
from app.services.notify import notify_many

admin_only = require_role("admin")
router = APIRouter(prefix="/api/admin", tags=["admin"])


def _get(db: Session, model, id_: int, label: str):
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return obj


def _apply(obj, data: BaseModel) -> None:
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(obj, key, value)


# ---------------------------------------------------------------- stats

class StatsOut(BaseModel):
    students: int
    mentors: int
    enrollments: dict[str, int]
    revenue_inr: int
    pending_reviews: int
    certificates_issued: int
    quiz_attempts: int


@router.get("/stats", response_model=StatsOut)
def stats(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where))

    by_status = dict(db.execute(select(Enrollment.status, func.count()).group_by(Enrollment.status)).all())
    revenue = db.scalar(
        select(func.coalesce(func.sum(Program.price_inr), 0))
        .join(Enrollment, Enrollment.program_id == Program.id)
        .where(Enrollment.status.in_(("active", "completed")))
    )
    return StatsOut(
        students=count(User, User.role == "student"),
        mentors=count(User, User.role == "mentor", User.is_active.is_(True)),
        enrollments={s: by_status.get(s, 0) for s in ("pending_payment", "active", "completed", "cancelled")},
        revenue_inr=revenue,
        pending_reviews=count(Submission, Submission.status == "pending"),
        certificates_issued=count(Certificate, Certificate.revoked.is_(False)),
        quiz_attempts=count(QuizAttempt),
    )


# ---------------------------------------------------------------- users

class AdminUserOut(UserOut):
    is_active: bool


class UserCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    role: str = Field(pattern="^(mentor|admin)$")  # students sign up themselves (age and consent rules)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()

    @field_validator("password")
    @classmethod
    def _strong(cls, v: str) -> str:
        if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
            raise ValueError("Password needs at least one letter and one number")
        return v


class UserUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=120)
    role: str | None = Field(default=None, pattern="^(student|mentor|admin)$")
    is_active: bool | None = None


@router.get("/users", response_model=list[AdminUserOut])
def list_users(
    role: str | None = Query(default=None, pattern="^(student|mentor|admin)$"),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    stmt = select(User).order_by(User.id.desc()).limit(limit).offset(offset)
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(User.name).like(like), User.email.like(like)))
    return db.scalars(stmt).all()


@router.post("/users", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreateIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already registered")
    user = User(name=data.name, email=data.email, role=data.role, password_hash=hash_password(data.password))
    db.add(user)
    db.flush()
    audit(db, admin, f"user.create_{data.role}", "user", user.id)
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(user_id: int, data: UserUpdateIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    user = _get(db, User, user_id, "User")
    if user.id == admin.id and (data.is_active is False or (data.role and data.role != "admin")):
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot remove your own admin access")
    _apply(user, data)
    audit(db, admin, "user.update", "user", user.id)
    db.commit()
    return user


# ---------------------------------------------------------------- enrolments

@router.get("/enrollments", response_model=list[EnrollmentOut])
def list_enrollments(
    status_: str | None = Query(default=None, alias="status", pattern="^(pending_payment|active|completed|cancelled)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    stmt = select(Enrollment).order_by(Enrollment.id.desc()).limit(limit).offset(offset)
    if status_:
        stmt = stmt.where(Enrollment.status == status_)
    return [enrollment_out(db, e) for e in db.scalars(stmt)]


@router.post("/enrollments/{enrollment_id}/cancel", response_model=EnrollmentOut)
def cancel_enrollment(enrollment_id: int, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    e = _get(db, Enrollment, enrollment_id, "Enrolment")
    if e.status not in ("pending_payment", "active"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Enrolment is {e.status}")
    e.status = "cancelled"
    audit(db, admin, "enrollment.cancel", "enrollment", e.id)
    db.commit()
    return enrollment_out(db, e)


# ---------------------------------------------------------------- tracks and programs

class TrackIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    slug: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
    title: str = Field(min_length=3, max_length=120)
    summary: str = Field(default="", max_length=1000)


class TrackUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=3, max_length=120)
    summary: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class AdminTrackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    summary: str
    is_active: bool


class ProgramIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    months: int = Field(ge=3, le=6)
    price_inr: int = Field(ge=0, le=100_000)

    @field_validator("months")
    @classmethod
    def _three_or_six(cls, v: int) -> int:
        if v not in (3, 6):
            raise ValueError("Programs are 3 or 6 months")
        return v


class ProgramUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_inr: int = Field(ge=0, le=100_000)


class AdminProgramOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    track_id: int
    months: int
    price_inr: int
    total_weeks: int


def _track_by_slug(db: Session, slug: str) -> Track:
    track = db.scalar(select(Track).where(Track.slug == slug))
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    return track


@router.get("/tracks", response_model=list[AdminTrackOut])
def admin_tracks(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return db.scalars(select(Track).order_by(Track.id)).all()


@router.post("/tracks", response_model=AdminTrackOut, status_code=status.HTTP_201_CREATED)
def create_track(data: TrackIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    if db.scalar(select(Track.id).where(Track.slug == data.slug)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A track with this slug exists")
    track = Track(**data.model_dump(), is_active=False)  # new tracks start hidden until content is ready
    db.add(track)
    db.flush()
    audit(db, admin, "track.create", "track", track.id)
    db.commit()
    return track


@router.patch("/tracks/{slug}", response_model=AdminTrackOut)
def update_track(slug: str, data: TrackUpdateIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    track = _track_by_slug(db, slug)
    _apply(track, data)
    audit(db, admin, "track.update", "track", track.id)
    db.commit()
    return track


@router.post("/tracks/{slug}/programs", response_model=AdminProgramOut, status_code=status.HTTP_201_CREATED)
def create_program(slug: str, data: ProgramIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    track = _track_by_slug(db, slug)
    if db.scalar(select(Program.id).where(Program.track_id == track.id, Program.months == data.months)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This track already has that program")
    program = Program(track_id=track.id, months=data.months, price_inr=data.price_inr, total_weeks=data.months * 4)
    db.add(program)
    db.flush()
    audit(db, admin, "program.create", "program", program.id)
    db.commit()
    return program


@router.patch("/programs/{program_id}", response_model=AdminProgramOut)
def update_program(
    program_id: int, data: ProgramUpdateIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)
):
    program = _get(db, Program, program_id, "Program")
    program.price_inr = data.price_inr  # existing enrolments keep what they paid (revenue uses current price)
    audit(db, admin, "program.update_price", "program", program.id)
    db.commit()
    return program


# ---------------------------------------------------------------- weekly tasks

class TaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    week_no: int = Field(ge=1, le=52)
    title: str = Field(min_length=3, max_length=200)
    brief: str = Field(min_length=10, max_length=5000)
    deliverables: str = Field(default="", max_length=3000)
    resources: str = Field(default="", max_length=3000)


class TaskUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=3, max_length=200)
    brief: str | None = Field(default=None, min_length=10, max_length=5000)
    deliverables: str | None = Field(default=None, max_length=3000)
    resources: str | None = Field(default=None, max_length=3000)


class AdminTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    week_no: int
    title: str
    brief: str
    deliverables: str
    resources: str


@router.get("/programs/{program_id}/tasks", response_model=list[AdminTaskOut])
def admin_tasks(program_id: int, _: User = Depends(admin_only), db: Session = Depends(get_db)):
    _get(db, Program, program_id, "Program")
    return db.scalars(select(Task).where(Task.program_id == program_id).order_by(Task.week_no)).all()


@router.post("/programs/{program_id}/tasks", response_model=AdminTaskOut, status_code=status.HTTP_201_CREATED)
def create_task(program_id: int, data: TaskIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    program = _get(db, Program, program_id, "Program")
    if data.week_no > program.total_weeks:
        raise HTTPException(422, f"This program has {program.total_weeks} weeks")
    if db.scalar(select(Task.id).where(Task.program_id == program.id, Task.week_no == data.week_no)):
        raise HTTPException(status.HTTP_409_CONFLICT, "That week already has a task")
    task = Task(program_id=program.id, **data.model_dump())
    db.add(task)
    db.flush()
    audit(db, admin, "task.create", "task", task.id)
    db.commit()
    return task


@router.patch("/tasks/{task_id}", response_model=AdminTaskOut)
def update_task(task_id: int, data: TaskUpdateIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    task = _get(db, Task, task_id, "Task")
    _apply(task, data)
    audit(db, admin, "task.update", "task", task.id)
    db.commit()
    return task


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    task = _get(db, Task, task_id, "Task")
    if db.scalar(select(Submission.id).where(Submission.task_id == task.id).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Students have submitted work for this task; edit it instead")
    db.delete(task)
    audit(db, admin, "task.delete", "task", task_id)
    db.commit()


# ---------------------------------------------------------------- skill test questions

class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=10, max_length=500)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    difficulty: int = Field(default=1, ge=1, le=3)

    @field_validator("options")
    @classmethod
    def _distinct(cls, v: list[str]) -> list[str]:
        v = [o.strip() for o in v]
        if any(not o or len(o) > 200 for o in v) or len(set(v)) != 4:
            raise ValueError("Need 4 different, non-empty options")
        return v


class QuestionUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: str | None = Field(default=None, pattern="^(draft|approved)$")
    difficulty: int | None = Field(default=None, ge=1, le=3)


class AdminQuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    track_id: int
    text: str
    options: list[str]
    correct_index: int
    difficulty: int
    status: str


@router.get("/tracks/{slug}/questions", response_model=list[AdminQuestionOut])
def admin_questions(
    slug: str,
    status_: str | None = Query(default=None, alias="status", pattern="^(draft|approved)$"),
    _: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    track = _track_by_slug(db, slug)
    stmt = select(TestQuestion).where(TestQuestion.track_id == track.id).order_by(TestQuestion.id)
    if status_:
        stmt = stmt.where(TestQuestion.status == status_)
    return db.scalars(stmt).all()


@router.post("/tracks/{slug}/questions", response_model=AdminQuestionOut, status_code=status.HTTP_201_CREATED)
def create_question(slug: str, data: QuestionIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    track = _track_by_slug(db, slug)
    q = TestQuestion(track_id=track.id, status="approved", **data.model_dump())  # written by a person
    db.add(q)
    db.flush()
    audit(db, admin, "question.create", "test_question", q.id)
    db.commit()
    return q


@router.patch("/questions/{question_id}", response_model=AdminQuestionOut)
def update_question(
    question_id: int, data: QuestionUpdateIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)
):
    """Text, options and answers are not editable once written (old attempts must keep their meaning);
    retire a question by setting it back to draft and add a new one."""
    q = _get(db, TestQuestion, question_id, "Question")
    _apply(q, data)
    audit(db, admin, "question.update", "test_question", q.id)
    db.commit()
    return q


# ---------------------------------------------------------------- quizzes

class QuizQuestionIn(QuestionIn):
    difficulty: int = Field(default=1, ge=1, le=3, exclude=True)


class QuizIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=2000)
    prize_text: str = Field(default="", max_length=300)
    starts_at: datetime
    ends_at: datetime
    is_published: bool = False
    questions: list[QuizQuestionIn] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _window(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("The quiz must end after it starts")
        if self.starts_at.tzinfo is None:
            raise ValueError("Give times with a time zone, for example 2026-12-10T18:00:00+05:30")
        return self


class QuizUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    prize_text: str | None = Field(default=None, max_length=300)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    is_published: bool | None = None


class AdminQuizOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    prize_text: str
    starts_at: datetime
    ends_at: datetime
    is_published: bool
    question_count: int = 0
    attempts: int = 0


def _announce_quiz(db: Session, quiz: Quiz) -> None:
    students = list(db.scalars(select(User.id).where(User.role == "student", User.is_active.is_(True))))
    notify_many(db, students, "quiz_published", f"New free quiz: {quiz.title}",
                quiz.prize_text or "Free to enter. One attempt.", link=f"/quizzes/{quiz.id}",
                dedupe_key=f"quiz:{quiz.id}")


def _quiz_out(db: Session, quiz: Quiz) -> AdminQuizOut:
    out = AdminQuizOut.model_validate(quiz)
    out.question_count = db.scalar(select(func.count()).select_from(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id))
    out.attempts = db.scalar(select(func.count()).select_from(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id))
    return out


@router.get("/quizzes", response_model=list[AdminQuizOut])
def admin_quizzes(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [_quiz_out(db, q) for q in db.scalars(select(Quiz).order_by(Quiz.starts_at.desc()))]


@router.post("/quizzes", response_model=AdminQuizOut, status_code=status.HTTP_201_CREATED)
def create_quiz(data: QuizIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    quiz = Quiz(**data.model_dump(exclude={"questions"}))
    db.add(quiz)
    db.flush()
    db.add_all(QuizQuestion(quiz_id=quiz.id, text=q.text, options=q.options, correct_index=q.correct_index)
               for q in data.questions)
    audit(db, admin, "quiz.create", "quiz", quiz.id)
    if quiz.is_published:
        _announce_quiz(db, quiz)
    db.commit()
    return _quiz_out(db, quiz)


@router.patch("/quizzes/{quiz_id}", response_model=AdminQuizOut)
def update_quiz(quiz_id: int, data: QuizUpdateIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    quiz = _get(db, Quiz, quiz_id, "Quiz")
    _apply(quiz, data)
    if quiz.ends_at <= quiz.starts_at:
        db.rollback()
        raise HTTPException(422, "The quiz must end after it starts")
    audit(db, admin, "quiz.update", "quiz", quiz.id)
    if quiz.is_published:
        _announce_quiz(db, quiz)
    db.commit()
    return _quiz_out(db, quiz)
