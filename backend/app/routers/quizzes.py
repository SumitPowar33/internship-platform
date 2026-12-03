"""Free quizzes (always free to enter: Online Gaming Act 2025), one attempt each, live leaderboard.

Timing is done by the server: /start returns a signed start token, /submit measures the time
from it. The leaderboard streams over Server-Sent Events and updates within a few seconds.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal, get_db
from app.deps import get_current_user
from app.models import Quiz, QuizAttempt, QuizQuestion, User

router = APIRouter(prefix="/api/quizzes", tags=["quizzes"])

LEADERBOARD_SIZE = 50
MAX_QUIZ_MINUTES = 120  # a start token is valid this long
POLL_SECONDS = 2.0
HEARTBEAT_SECONDS = 15.0
STREAM_MAX_SECONDS = 15 * 60  # browsers reconnect automatically after this


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _state(q: Quiz, now: datetime | None = None) -> str:
    now = now or _now()
    if now < q.starts_at:
        return "upcoming"
    if now > q.ends_at:
        return "closed"
    return "open"


def display_name(full_name: str) -> str:
    """'Priya Deshmukh' -> 'Priya D.' (leaderboards are public)."""
    parts = full_name.split()
    if not parts:
        return "Student"
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


class QuizOut(BaseModel):
    id: int
    title: str
    description: str
    prize_text: str
    starts_at: datetime
    ends_at: datetime
    state: str
    question_count: int
    entry: str = "free"


class QuizQuestionOut(BaseModel):
    id: int
    text: str
    options: list[str]


class QuizStartOut(BaseModel):
    quiz_id: int
    start_token: str
    questions: list[QuizQuestionOut]


class QuizSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_token: str = Field(max_length=2000)
    answers: list[int | None] = Field(max_length=200)


class LeaderRow(BaseModel):
    rank: int
    name: str
    score: int
    time_taken_ms: int


class QuizResultOut(BaseModel):
    score: int
    total: int
    time_taken_ms: int
    rank: int


def _published(db: Session, quiz_id: int) -> Quiz:
    quiz = db.get(Quiz, quiz_id)
    if quiz is None or not quiz.is_published:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quiz not found")
    return quiz


def _questions(db: Session, quiz_id: int) -> list[QuizQuestion]:
    return list(db.scalars(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz_id).order_by(QuizQuestion.id)))


def leaderboard(db: Session, quiz_id: int, limit: int = LEADERBOARD_SIZE) -> list[LeaderRow]:
    rows = db.execute(
        select(QuizAttempt.score, QuizAttempt.time_taken_ms, User.name)
        .join(User, User.id == QuizAttempt.user_id)
        .where(QuizAttempt.quiz_id == quiz_id)
        .order_by(QuizAttempt.score.desc(), QuizAttempt.time_taken_ms.asc(), QuizAttempt.id.asc())
        .limit(limit)
    ).all()
    return [LeaderRow(rank=i, name=display_name(n), score=s, time_taken_ms=t) for i, (s, t, n) in enumerate(rows, 1)]


@router.get("", response_model=list[QuizOut])
def list_quizzes(db: Session = Depends(get_db)):
    counts = dict(db.execute(select(QuizQuestion.quiz_id, func.count()).group_by(QuizQuestion.quiz_id)).all())
    quizzes = db.scalars(select(Quiz).where(Quiz.is_published.is_(True)).order_by(Quiz.starts_at.desc()))
    return [
        QuizOut(id=q.id, title=q.title, description=q.description, prize_text=q.prize_text, starts_at=q.starts_at,
                ends_at=q.ends_at, state=_state(q), question_count=counts.get(q.id, 0))
        for q in quizzes
    ]


def _start_token(quiz_id: int, user_id: int, started: datetime) -> str:
    payload = {"typ": "quiz_start", "quiz": quiz_id, "sub": str(user_id), "iat": started,
               "exp": started + timedelta(minutes=MAX_QUIZ_MINUTES)}
    return jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")


def _read_start_token(token: str, quiz_id: int, user_id: int) -> datetime:
    try:
        p = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], options={"require": ["exp", "iat"]})
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your quiz session expired. Start again.") from None
    if p.get("typ") != "quiz_start" or p.get("quiz") != quiz_id or p.get("sub") != str(user_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "This quiz session is not valid")
    return datetime.fromtimestamp(p["iat"], tz=timezone.utc)


@router.post("/{quiz_id}/start", response_model=QuizStartOut)
def start_quiz(quiz_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = _published(db, quiz_id)
    if _state(quiz) != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This quiz is {_state(quiz)}")
    if db.scalar(select(QuizAttempt.id).where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == user.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already played this quiz")
    qs = _questions(db, quiz.id)
    return QuizStartOut(
        quiz_id=quiz.id,
        start_token=_start_token(quiz.id, user.id, _now().replace(microsecond=0)),
        questions=[QuizQuestionOut(id=q.id, text=q.text, options=q.options) for q in qs],
    )


@router.post("/{quiz_id}/submit", response_model=QuizResultOut)
def submit_quiz(
    quiz_id: int, data: QuizSubmitIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    quiz = _published(db, quiz_id)
    started = _read_start_token(data.start_token, quiz.id, user.id)
    now = _now()
    if now > quiz.ends_at + timedelta(minutes=2):
        raise HTTPException(status.HTTP_409_CONFLICT, "This quiz has closed")
    qs = _questions(db, quiz.id)
    if len(data.answers) != len(qs):
        raise HTTPException(422, f"Send exactly {len(qs)} answers")
    if any(a is not None and not 0 <= a < len(q.options) for a, q in zip(data.answers, qs, strict=True)):
        raise HTTPException(422, "An answer is out of range")
    score = sum(1 for a, q in zip(data.answers, qs, strict=True) if a == q.correct_index)
    took = max(0, int((now - started).total_seconds() * 1000))
    attempt = QuizAttempt(quiz_id=quiz.id, user_id=user.id, answers=data.answers, score=score, time_taken_ms=took)
    db.add(attempt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already played this quiz") from None
    better = db.scalar(
        select(func.count()).select_from(QuizAttempt).where(
            QuizAttempt.quiz_id == quiz.id,
            (QuizAttempt.score > score)
            | ((QuizAttempt.score == score) & (QuizAttempt.time_taken_ms < took))
            | ((QuizAttempt.score == score) & (QuizAttempt.time_taken_ms == took) & (QuizAttempt.id < attempt.id)),
        )
    )
    return QuizResultOut(score=score, total=len(qs), time_taken_ms=took, rank=better + 1)


@router.get("/{quiz_id}/leaderboard", response_model=list[LeaderRow])
def get_leaderboard(quiz_id: int, db: Session = Depends(get_db)):
    _published(db, quiz_id)
    return leaderboard(db, quiz_id)


def _snapshot(quiz_id: int) -> tuple[tuple[int, int], list[dict]]:
    with SessionLocal() as db:
        version = db.execute(
            select(func.count(), func.coalesce(func.max(QuizAttempt.id), 0)).where(QuizAttempt.quiz_id == quiz_id)
        ).one()
        return tuple(version), [r.model_dump() for r in leaderboard(db, quiz_id)]


async def leaderboard_events(quiz_id: int, request: Request, snapshot=_snapshot):
    """Send the leaderboard now and again whenever it changes; heartbeat comments keep proxies open."""
    loop = asyncio.get_running_loop()
    started = last_beat = loop.time()
    last_version = None
    while loop.time() - started < STREAM_MAX_SECONDS:
        if await request.is_disconnected():
            break
        version, rows = await run_in_threadpool(snapshot, quiz_id)
        if version != last_version:
            last_version = version
            yield f"event: leaderboard\ndata: {json.dumps(rows)}\n\n"
        elif loop.time() - last_beat >= HEARTBEAT_SECONDS:
            last_beat = loop.time()
            yield ": keep-alive\n\n"
        await asyncio.sleep(POLL_SECONDS)


@router.get("/{quiz_id}/leaderboard/stream")
def stream_leaderboard(quiz_id: int, request: Request, db: Session = Depends(get_db)):
    _published(db, quiz_id)
    return StreamingResponse(
        leaderboard_events(quiz_id, request, _snapshot),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
