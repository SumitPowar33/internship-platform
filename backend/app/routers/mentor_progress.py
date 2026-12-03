"""Mentor view of each assigned student's progress, with an early warning for students who stall.

Mentors see only students assigned to them; admins see everyone. Other enrollments give 404.
"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import Enrollment, Submission, Task, User, Viva
from app.routers.learning import enrollment_out
from app.services.gamification import IST, summary

router = APIRouter(prefix="/api/mentor", tags=["mentor"])

STALL_DAYS = 5


class StudentRow(BaseModel):
    enrollment_id: int
    user_id: int
    track_slug: str
    student_name: str
    track_title: str
    status: str
    current_week: int
    total_weeks: int
    approved: int
    waiting_review: int
    average_score: float | None
    streak: int
    last_active: date | None
    days_inactive: int | None
    needs_attention: bool
    reason: str


class WeekRow(BaseModel):
    week_no: int
    title: str
    unlocked: bool
    status: str  # not_started | pending | approved | changes_requested
    attempts: int
    score: int | None
    submitted_at: datetime | None
    viva: str | None
    ai_use: str | None


class StudentDetail(StudentRow):
    weeks: list[WeekRow]


def _visible(db: Session, user: User):
    q = select(Enrollment).where(Enrollment.status.in_(("active", "completed")))
    if user.role != "admin":
        q = q.where(Enrollment.mentor_id == user.id)
    return q


def _row(db: Session, e: Enrollment, today: date) -> StudentRow:
    info = enrollment_out(db, e)
    subs = db.scalars(select(Submission).where(Submission.enrollment_id == e.id).order_by(Submission.id)).all()
    latest: dict[int, Submission] = {}
    for s in subs:
        latest[s.task_id] = s
    approved = [s for s in latest.values() if s.status == "approved"]
    scores = [s.score for s in approved if s.score is not None]
    game = summary(db, e.user_id)
    inactive = (today - game.last_active).days if game.last_active else None
    started = e.start_date and (today - e.start_date).days >= STALL_DAYS
    reason = ""
    if e.status == "active":
        if inactive is None and started:
            reason = f"No activity since the program started {(today - e.start_date).days} days ago"
        elif inactive is not None and inactive >= STALL_DAYS:
            reason = f"No activity for {inactive} days"
        elif any(s.status == "changes_requested" for s in latest.values()) and inactive is not None and inactive >= 3:
            reason = "Changes requested and not resubmitted"
    student = db.get(User, e.user_id)
    return StudentRow(
        enrollment_id=e.id, user_id=student.id, track_slug=info.track_slug, student_name=student.name, track_title=info.track_title, status=e.status,
        current_week=info.current_week, total_weeks=info.total_weeks, approved=len(approved),
        waiting_review=sum(1 for s in latest.values() if s.status == "pending"),
        average_score=round(sum(scores) / len(scores), 1) if scores else None,
        streak=game.streak, last_active=game.last_active, days_inactive=inactive,
        needs_attention=bool(reason), reason=reason,
    )


@router.get("/students", response_model=list[StudentRow])
def my_students(user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    today = datetime.now(IST).date()
    rows = [_row(db, e, today) for e in db.scalars(_visible(db, user).order_by(Enrollment.id))]
    return sorted(rows, key=lambda r: (not r.needs_attention, -(r.days_inactive or 0), r.student_name))


@router.get("/students/{enrollment_id}", response_model=StudentDetail)
def student_detail(enrollment_id: int, user: User = Depends(require_role("mentor", "admin")),
                   db: Session = Depends(get_db)):
    e = db.scalar(_visible(db, user).where(Enrollment.id == enrollment_id))
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found")
    today = datetime.now(IST).date()
    row = _row(db, e, today)
    tasks = db.scalars(select(Task).where(Task.program_id == e.program_id).order_by(Task.week_no)).all()
    weeks = []
    for t in tasks:
        subs = db.scalars(select(Submission).where(Submission.enrollment_id == e.id, Submission.task_id == t.id)
                          .order_by(Submission.id)).all()
        last = subs[-1] if subs else None
        viva = db.scalar(select(Viva).where(Viva.submission_id == last.id)) if last else None
        weeks.append(WeekRow(
            week_no=t.week_no, title=t.title, unlocked=e.unlock_all or t.week_no <= row.current_week,
            status=last.status if last else "not_started", attempts=len(subs),
            score=last.score if last else None, submitted_at=last.created_at if last else None,
            viva=viva.status if viva else None, ai_use=viva.ai_use if viva else None,
        ))
    return StudentDetail(**row.model_dump(), weeks=weeks)
