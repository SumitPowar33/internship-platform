"""Enrolment, weekly tasks and submissions."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_role
from app.models import Enrollment, Program, Submission, Task, TaskSwap, Track, User
from app.schemas.learning import (
    EnrollIn,
    EnrollmentOut,
    EnrollResultOut,
    PaymentOut,
    SubmissionOut,
    SubmitIn,
    TaskOut,
)
from app.services.audit import audit
from app.services.notify import notify
from app.services.payments import get_payment_provider
from app.services.progress import current_week, is_unlocked

router = APIRouter(prefix="/api", tags=["learning"])

OPEN_STATUSES = ("pending_payment", "active")


def enrollment_out(db: Session, e: Enrollment) -> EnrollmentOut:
    program = db.get(Program, e.program_id)
    track = db.get(Track, program.track_id)
    mentor = db.get(User, e.mentor_id) if e.mentor_id else None
    return EnrollmentOut(
        id=e.id,
        status=e.status,
        track_slug=track.slug,
        track_title=track.title,
        months=program.months,
        price_inr=program.price_inr,
        total_weeks=program.total_weeks,
        start_date=e.start_date,
        current_week=current_week(e, program.total_weeks),
        mentor_name=mentor.name if mentor else None,
    )


@router.post("/enrollments", response_model=EnrollResultOut, status_code=status.HTTP_201_CREATED)
def enroll(data: EnrollIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    program = db.get(Program, data.program_id)
    track = db.get(Track, program.track_id) if program else None
    if program is None or not track.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Program not found")
    clash = db.scalar(
        select(Enrollment.id)
        .join(Program, Program.id == Enrollment.program_id)
        .where(Enrollment.user_id == user.id, Program.track_id == track.id, Enrollment.status.in_(OPEN_STATUSES))
    )
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have an enrolment in this track")
    enrollment = Enrollment(user_id=user.id, program_id=program.id, status="pending_payment")
    db.add(enrollment)
    db.flush()
    order = get_payment_provider().create_order(enrollment.id, program.price_inr)
    db.commit()
    return EnrollResultOut(enrollment=enrollment_out(db, enrollment), payment=PaymentOut(**order.__dict__))


@router.get("/enrollments/me", response_model=list[EnrollmentOut])
def my_enrollments(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Enrollment).where(Enrollment.user_id == user.id).order_by(Enrollment.id.desc()))
    return [enrollment_out(db, e) for e in rows]


def _can_view(user: User, e: Enrollment) -> bool:
    return user.role == "admin" or e.user_id == user.id or (user.role == "mentor" and e.mentor_id == user.id)


def _latest_submissions(db: Session, enrollment_id: int) -> dict[int, Submission]:
    latest: dict[int, Submission] = {}
    for s in db.scalars(
        select(Submission).where(Submission.enrollment_id == enrollment_id).order_by(Submission.id)
    ):
        latest[s.task_id] = s
    return latest


@router.get("/enrollments/{enrollment_id}/tasks", response_model=list[TaskOut])
def enrollment_tasks(enrollment_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    e = db.get(Enrollment, enrollment_id)
    if e is None or not _can_view(user, e):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Enrolment not found")
    if e.status not in ("active", "completed"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Your program starts once payment is confirmed")
    program = db.get(Program, e.program_id)
    latest = _latest_submissions(db, e.id)
    swaps = {s.task_id: s for s in db.scalars(select(TaskSwap).where(TaskSwap.enrollment_id == e.id))}
    out = []
    for t in db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no)):
        open_ = is_unlocked(e, t.week_no, program.total_weeks)
        sub = latest.get(t.id)
        swap = swaps.get(t.id)  # a mentor-approved version of this week for this student
        out.append(TaskOut(
            id=t.id,
            week_no=t.week_no,
            title=swap.title if swap else t.title,
            unlocked=open_,
            brief=(swap.brief if swap else t.brief) if open_ else None,
            deliverables=(swap.deliverables if swap else t.deliverables) if open_ else None,
            tailored_reason=(swap.reason or "Tailored by your mentor") if swap else None,
            resources=t.resources if open_ else None,
            latest_submission=SubmissionOut.model_validate(sub) if sub else None,
        ))
    return out


@router.post("/tasks/{task_id}/submissions", response_model=SubmissionOut, status_code=status.HTTP_201_CREATED)
def submit_work(
    task_id: int, data: SubmitIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)
):
    task = db.get(Task, task_id)
    e = None
    if task is not None:
        e = db.scalar(
            select(Enrollment)
            .where(Enrollment.user_id == user.id, Enrollment.program_id == task.program_id)
            .order_by(Enrollment.id.desc())
            .limit(1)
        )
    if task is None or e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    if e.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "You can submit work only while your program is active")
    program = db.get(Program, task.program_id)
    if not is_unlocked(e, task.week_no, program.total_weeks):
        raise HTTPException(status.HTTP_409_CONFLICT, "This week is not open yet")
    last = _latest_submissions(db, e.id).get(task.id)
    if last is not None and last.status == "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Your last submission is still waiting for review")
    if last is not None and last.status == "approved":
        raise HTTPException(status.HTTP_409_CONFLICT, "This task is already approved")
    sub = Submission(enrollment_id=e.id, task_id=task.id, url=data.url, notes=data.notes, status="pending")
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


@router.get("/submissions/me", response_model=list[SubmissionOut])
def my_submissions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(
        select(Submission)
        .join(Enrollment, Enrollment.id == Submission.enrollment_id)
        .where(Enrollment.user_id == user.id)
        .order_by(Submission.id.desc())
    ).all()


class ActivateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date | None = None
    unlock_all: bool = False


@router.post("/admin/enrollments/{enrollment_id}/activate", response_model=EnrollmentOut)
def activate_enrollment(
    enrollment_id: int,
    data: ActivateIn | None = None,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    data = data or ActivateIn()
    e = db.get(Enrollment, enrollment_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Enrolment not found")
    if e.status != "pending_payment":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Enrolment is already {e.status}")
    e.status = "active"
    e.start_date = data.start_date or date.today()
    e.unlock_all = data.unlock_all
    audit(db, admin, "enrollment.activate", "enrollment", e.id)
    notify(db, e.user_id, "program_started", "Your program has started",
           "Payment confirmed. Week 1 is open: open your dashboard to see this week's task.",
           link=f"/learn/{e.id}", dedupe_key=f"started:{e.id}")
    db.commit()
    return enrollment_out(db, e)
