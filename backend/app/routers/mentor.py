"""Mentor review queue and reviews; admin assigns mentors."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import Enrollment, Program, Submission, Task, Track, User, Viva
from app.routers.learning import enrollment_out
from app.schemas.learning import EnrollmentOut, SubmissionOut
from app.services.audit import audit
from app.services.fairness import maybe_sample
from app.services.notify import notify

router = APIRouter(prefix="/api", tags=["mentor"])


class QueueItemOut(BaseModel):
    submission_id: int
    enrollment_id: int
    student_name: str
    track_title: str
    week_no: int
    task_title: str
    url: str
    notes: str
    attempt_no: int
    submitted_at: datetime
    viva_status: str | None = None  # open | answered | unsupported | failed, or None if not started
    viva_ai_score: int | None = None  # AI draft; the mentor decides
    ai_use: str | None = None  # student's own statement: none | some | most


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    score: int = Field(ge=0, le=10)
    feedback: str = Field(min_length=10, max_length=4000)
    decision: Literal["approved", "changes_requested"]


class ReviewOut(BaseModel):
    submission: SubmissionOut
    enrollment_status: str


class AssignMentorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mentor_id: int


def _reviewable(db: Session, submission_id: int, reviewer: User) -> tuple[Submission, Enrollment]:
    sub = db.get(Submission, submission_id)
    e = db.get(Enrollment, sub.enrollment_id) if sub else None
    if sub is None or (reviewer.role == "mentor" and e.mentor_id != reviewer.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found")
    return sub, e


@router.get("/mentor/queue", response_model=list[QueueItemOut])
def review_queue(reviewer: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    q = (
        select(Submission, Enrollment, User, Task, Track)
        .join(Enrollment, Enrollment.id == Submission.enrollment_id)
        .join(User, User.id == Enrollment.user_id)
        .join(Task, Task.id == Submission.task_id)
        .join(Program, Program.id == Task.program_id)
        .join(Track, Track.id == Program.track_id)
        .where(Submission.status == "pending")
        .order_by(Submission.created_at, Submission.id)
    )
    if reviewer.role == "mentor":
        q = q.where(Enrollment.mentor_id == reviewer.id)
    items = []
    for sub, e, student, task, track in db.execute(q).all():
        attempt_no = db.scalar(
            select(func.count()).select_from(Submission)
            .where(Submission.enrollment_id == e.id, Submission.task_id == task.id, Submission.id <= sub.id)
        )
        viva = db.query(Viva).filter(Viva.submission_id == sub.id).one_or_none()
        items.append(QueueItemOut(
            viva_status=viva.status if viva else None,
            viva_ai_score=viva.ai_score if viva else None,
            ai_use=viva.ai_use if viva else None,
            submission_id=sub.id,
            enrollment_id=e.id,
            student_name=student.name,
            track_title=track.title,
            week_no=task.week_no,
            task_title=task.title,
            url=sub.url,
            notes=sub.notes,
            attempt_no=attempt_no,
            submitted_at=sub.created_at,
        ))
    return items


def _all_tasks_approved(db: Session, e: Enrollment) -> bool:
    total = db.scalar(select(func.count()).select_from(Task).where(Task.program_id == e.program_id))
    approved = db.scalar(
        select(func.count(func.distinct(Submission.task_id)))
        .where(Submission.enrollment_id == e.id, Submission.status == "approved")
    )
    return total > 0 and approved >= total


@router.post("/mentor/submissions/{submission_id}/review", response_model=ReviewOut)
def review(
    submission_id: int,
    data: ReviewIn,
    reviewer: User = Depends(require_role("mentor", "admin")),
    db: Session = Depends(get_db),
):
    sub, e = _reviewable(db, submission_id, reviewer)
    if sub.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "This submission was already reviewed")
    sub.score = data.score
    sub.feedback = data.feedback
    sub.status = data.decision
    sub.reviewed_by = reviewer.id
    sub.reviewed_at = datetime.now(timezone.utc)
    audit(db, reviewer, f"submission.{data.decision}", "submission", sub.id)
    db.flush()
    maybe_sample(db, sub, reviewer)  # ~5% get a silent, blind second review
    task = db.get(Task, sub.task_id)
    if data.decision == "approved":
        notify(db, e.user_id, "feedback_received", f"Week {task.week_no} approved: {data.score}/10",
               "Your mentor approved your work. Read the feedback.", link=f"/learn/{e.id}")
    else:
        notify(db, e.user_id, "changes_requested", f"Week {task.week_no}: changes requested",
               "Your mentor asked for changes. Read the feedback and submit again.", link=f"/learn/{e.id}")
    if data.decision == "approved" and e.status == "active" and _all_tasks_approved(db, e):
        e.status = "completed"
        audit(db, reviewer, "enrollment.complete", "enrollment", e.id)
        notify(db, e.user_id, "certificate_ready", "Your certificate is ready",
               "Every task is approved. Claim your certificate and share it.",
               link="/certificates", dedupe_key=f"cert:{e.id}")
    db.commit()
    db.refresh(sub)
    return ReviewOut(submission=SubmissionOut.model_validate(sub), enrollment_status=e.status)


@router.post("/admin/enrollments/{enrollment_id}/assign-mentor", response_model=EnrollmentOut)
def assign_mentor(
    enrollment_id: int,
    data: AssignMentorIn,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    e = db.get(Enrollment, enrollment_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Enrolment not found")
    mentor = db.get(User, data.mentor_id)
    if mentor is None or mentor.role != "mentor" or not mentor.is_active:
        raise HTTPException(422, "Choose an active mentor")
    e.mentor_id = mentor.id
    audit(db, admin, "enrollment.assign_mentor", "enrollment", e.id)
    db.commit()
    return enrollment_out(db, e)
