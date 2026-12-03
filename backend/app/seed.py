"""Seed starter content. Safe to run many times: it only adds what is missing.

    python -m app.seed

Demo users (admin, mentor, student) are added only when ENV is dev or test.
Their password comes from DEMO_PASSWORD (a dev-only default is used if it is not set).
"""

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Concept, Program, Quiz, QuizQuestion, Task, TestQuestion, Track, User
from app.security import hash_password
from app.seed_data import CONCEPTS, DEFAULT_DELIVERABLES, FREE_QUIZ, PRICES, TRACKS, WEEKS

DEMO_ENVS = ("dev", "test")
DEMO_USERS = [
    ("Demo Admin", "admin@internforge.dev", "admin"),
    ("Demo Mentor", "mentor@internforge.dev", "mentor"),
    ("Demo Student", "student@internforge.dev", "student"),
]


@dataclass
class SeedReport:
    added: dict[str, int] = field(default_factory=dict)

    def add(self, kind: str, n: int = 1) -> None:
        self.added[kind] = self.added.get(kind, 0) + n


def _seed_track(db: Session, data: dict, report: SeedReport) -> None:
    track = db.scalar(select(Track).where(Track.slug == data["slug"]))
    if track is None:
        track = Track(slug=data["slug"], title=data["title"], summary=data["summary"])
        db.add(track)
        db.flush()
        report.add("tracks")

    for months in (3, 6):
        program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == months))
        if program is None:
            program = Program(
                track_id=track.id, months=months, price_inr=PRICES[months], total_weeks=WEEKS[months]
            )
            db.add(program)
            db.flush()
            report.add("programs")
        existing_weeks = set(db.scalars(select(Task.week_no).where(Task.program_id == program.id)))
        for week_no, (title, brief) in enumerate(data["tasks"][: WEEKS[months]], start=1):
            if week_no not in existing_weeks:
                db.add(Task(
                    program_id=program.id, week_no=week_no, title=title, brief=brief,
                    deliverables=DEFAULT_DELIVERABLES,
                ))
                report.add("tasks")

    existing_q = set(db.scalars(select(TestQuestion.text).where(TestQuestion.track_id == track.id)))
    for text, options, correct, difficulty in data["questions"]:
        if text not in existing_q:
            db.add(TestQuestion(
                track_id=track.id, text=text, options=options, correct_index=correct,
                difficulty=difficulty, status="approved",
            ))
            report.add("test_questions")


def _seed_quiz(db: Session, report: SeedReport, now: datetime) -> None:
    if db.scalar(select(Quiz.id).where(Quiz.title == FREE_QUIZ["title"])):
        return
    quiz = Quiz(
        title=FREE_QUIZ["title"],
        description=FREE_QUIZ["description"],
        prize_text=FREE_QUIZ["prize_text"],
        starts_at=now,
        ends_at=now + timedelta(days=FREE_QUIZ["days_open"]),
        is_published=True,
    )
    db.add(quiz)
    db.flush()
    for text, options, correct in FREE_QUIZ["questions"]:
        db.add(QuizQuestion(quiz_id=quiz.id, text=text, options=options, correct_index=correct))
    report.add("quizzes")


def _seed_concepts(db: Session, report: SeedReport) -> None:
    for c in CONCEPTS:
        if db.scalar(select(Concept.id).where(Concept.slug == c["slug"])):
            continue
        track_id = db.scalar(select(Track.id).where(Track.slug == c["track"]))
        db.add(Concept(
            slug=c["slug"], track_id=track_id, week_no=c["week_no"], title=c["title"], summary=c["summary"],
            minutes=c["minutes"], model_url=c["model_url"], steps=c["steps"], supports_ar=True, is_published=True,
        ))
        report.add("concepts")


def _seed_demo_users(db: Session, report: SeedReport) -> None:
    password_hash = hash_password(os.environ.get("DEMO_PASSWORD", "Demo@12345"))
    for name, email, role in DEMO_USERS:
        if not db.scalar(select(User.id).where(User.email == email)):
            db.add(User(name=name, email=email, password_hash=password_hash, role=role))
            report.add("demo_users")


def run_seed(db: Session, env: str | None = None, now: datetime | None = None) -> SeedReport:
    env = env or get_settings().env
    report = SeedReport()
    for data in TRACKS:
        _seed_track(db, data, report)
    _seed_quiz(db, report, now or datetime.now(timezone.utc))
    db.flush()
    _seed_concepts(db, report)
    if env in DEMO_ENVS:
        _seed_demo_users(db, report)
    db.flush()
    return report


def main() -> None:  # pragma: no cover - thin CLI wrapper
    with SessionLocal() as db:
        report = run_seed(db)
        db.commit()
    print("Seed done. Added:", report.added or "nothing (already up to date)")


if __name__ == "__main__":  # pragma: no cover
    main()
