import random
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.deps import get_current_user
from app.models import Task, TestAttempt, TestQuestion, Track, User
from app.schemas.tracks import (
    AttemptSummaryOut,
    QuestionOut,
    TestResultOut,
    TestStartOut,
    TestSubmitIn,
    TrackDetailOut,
    TrackOut,
    WeekOut,
)
from app.services.skill_test import (
    GRACE_SECONDS,
    QUESTIONS_PER_TEST,
    TIME_LIMIT_MINUTES,
    level_for,
    percent_of,
    placement_message,
    score_answers,
)

router = APIRouter(prefix="/api", tags=["tracks", "skill test"])

_rng = random.SystemRandom()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _active_track(db: Session, slug: str) -> Track:
    track = db.scalar(
        select(Track).where(Track.slug == slug, Track.is_active.is_(True)).options(selectinload(Track.programs))
    )
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    return track


@router.get("/tracks", response_model=list[TrackOut])
def list_tracks(db: Session = Depends(get_db)):
    return db.scalars(
        select(Track).where(Track.is_active.is_(True)).options(selectinload(Track.programs)).order_by(Track.id)
    ).all()


@router.get("/tracks/{slug}", response_model=TrackDetailOut)
def track_detail(slug: str, db: Session = Depends(get_db)):
    track = _active_track(db, slug)
    longest = max(track.programs, key=lambda p: p.total_weeks, default=None)
    weeks = []
    if longest is not None:
        weeks = db.execute(
            select(Task.week_no, Task.title).where(Task.program_id == longest.id).order_by(Task.week_no)
        ).all()
    return TrackDetailOut(
        slug=track.slug,
        title=track.title,
        summary=track.summary,
        programs=track.programs,
        curriculum=[WeekOut(week_no=w, title=t) for w, t in weeks],
    )


def _expires_at(attempt: TestAttempt) -> datetime:
    return attempt.started_at + timedelta(minutes=TIME_LIMIT_MINUTES)


def _questions_for(db: Session, ids: list[int]) -> list[TestQuestion]:
    by_id = {q.id: q for q in db.scalars(select(TestQuestion).where(TestQuestion.id.in_(ids)))}
    return [by_id[i] for i in ids if i in by_id]


@router.post("/tests/{track_slug}/start", response_model=TestStartOut)
def start_test(track_slug: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    track = _active_track(db, track_slug)

    # Reuse an unfinished attempt that is still on time, so reloading the page cannot
    # be used to draw new questions.
    open_attempt = db.scalar(
        select(TestAttempt)
        .where(
            TestAttempt.user_id == user.id,
            TestAttempt.track_id == track.id,
            TestAttempt.submitted_at.is_(None),
            TestAttempt.started_at > _now() - timedelta(minutes=TIME_LIMIT_MINUTES),
        )
        .order_by(TestAttempt.started_at.desc())
        .limit(1)
    )
    if open_attempt is None:
        pool = list(db.scalars(
            select(TestQuestion.id).where(TestQuestion.track_id == track.id, TestQuestion.status == "approved")
        ))
        if not pool:
            raise HTTPException(status.HTTP_409_CONFLICT, "This test is not ready yet")
        picked = _rng.sample(pool, min(QUESTIONS_PER_TEST, len(pool)))
        open_attempt = TestAttempt(user_id=user.id, track_id=track.id, question_ids=picked, started_at=_now())
        db.add(open_attempt)
        db.commit()
        db.refresh(open_attempt)

    questions = _questions_for(db, open_attempt.question_ids)
    return TestStartOut(
        attempt_id=open_attempt.id,
        track_slug=track.slug,
        time_limit_minutes=TIME_LIMIT_MINUTES,
        expires_at=_expires_at(open_attempt),
        questions=[QuestionOut(id=q.id, text=q.text, options=q.options) for q in questions],
    )


def _own_attempt(db: Session, attempt_id: int, user: User) -> TestAttempt:
    attempt = db.get(TestAttempt, attempt_id)
    if attempt is None or attempt.user_id != user.id:  # same answer for "missing" and "not yours"
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    return attempt


@router.post("/tests/attempts/{attempt_id}/submit", response_model=TestResultOut)
def submit_test(
    attempt_id: int,
    data: TestSubmitIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    attempt = _own_attempt(db, attempt_id, user)
    if attempt.submitted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This test was already submitted")
    if _now() > _expires_at(attempt) + timedelta(seconds=GRACE_SECONDS):
        raise HTTPException(status.HTTP_409_CONFLICT, "Time is over for this attempt. Start a new test.")

    questions = _questions_for(db, attempt.question_ids)
    if len(data.answers) != len(questions):
        raise HTTPException(422, f"Send exactly {len(questions)} answers")
    for given, q in zip(data.answers, questions, strict=True):
        if given is not None and not 0 <= given < len(q.options):
            raise HTTPException(422, "An answer is out of range")

    score = score_answers(data.answers, [q.correct_index for q in questions])
    percent = percent_of(score, len(questions))
    level = level_for(percent)
    attempt.answers = data.answers
    attempt.score = score
    attempt.level = level
    attempt.submitted_at = _now()
    db.commit()

    track = db.get(Track, attempt.track_id)
    return TestResultOut(
        attempt_id=attempt.id,
        track_slug=track.slug,
        score=score,
        total=len(questions),
        percent=percent,
        level=level,
        message=placement_message(level),
    )


@router.get("/tests/attempts/me", response_model=list[AttemptSummaryOut])
def my_attempts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(TestAttempt, Track.slug)
        .join(Track, Track.id == TestAttempt.track_id)
        .where(TestAttempt.user_id == user.id)
        .order_by(TestAttempt.started_at.desc())
    ).all()
    return [
        AttemptSummaryOut(
            attempt_id=a.id,
            track_slug=slug,
            score=a.score,
            total=len(a.question_ids),
            level=a.level,
            started_at=a.started_at,
            submitted_at=a.submitted_at,
        )
        for a, slug in rows
    ]

