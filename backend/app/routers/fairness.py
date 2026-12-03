"""Blind second reviews for mentors, and fairness stats for admins."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import FairnessCheck, Program, Submission, Task, Track, User
from app.services.fairness import mentor_stats

router = APIRouter(prefix="/api", tags=["fairness"])


class SecondReviewOut(BaseModel):
    id: int
    track_title: str
    week_no: int
    task_title: str
    brief: str
    url: str
    notes: str
    # no student name and no first score: the second review is blind


class SecondScoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    score: int = Field(ge=0, le=10)
    note: str = Field("", max_length=1000)


class MentorStatsOut(BaseModel):
    mentor_id: int
    name: str
    reviews: int
    average_score: float | None
    changes_rate: float | None
    median_hours: float | None
    checks_done: int
    average_gap: float | None
    label: str


@router.get("/mentor/second-reviews", response_model=list[SecondReviewOut])
def my_second_reviews(user: User = Depends(require_role("mentor")), db: Session = Depends(get_db)):
    rows = db.execute(
        select(FairnessCheck, Submission, Task, Track)
        .join(Submission, Submission.id == FairnessCheck.submission_id)
        .join(Task, Task.id == Submission.task_id)
        .join(Program, Program.id == Task.program_id)
        .join(Track, Track.id == Program.track_id)
        .where(FairnessCheck.second_mentor_id == user.id, FairnessCheck.done_at.is_(None))
        .order_by(FairnessCheck.id)
    ).all()
    return [SecondReviewOut(id=c.id, track_title=tr.title, week_no=t.week_no, task_title=t.title, brief=t.brief,
                            url=s.url, notes=s.notes) for c, s, t, tr in rows]


@router.post("/mentor/second-reviews/{check_id}", status_code=status.HTTP_204_NO_CONTENT)
def submit_second_review(check_id: int, data: SecondScoreIn, user: User = Depends(require_role("mentor")),
                         db: Session = Depends(get_db)):
    c = db.get(FairnessCheck, check_id)
    if c is None or c.second_mentor_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Second review not found")
    if c.done_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already scored")
    c.second_score, c.second_note, c.done_at = data.score, data.note, datetime.now(timezone.utc)
    db.commit()


@router.get("/admin/mentor-stats", response_model=list[MentorStatsOut])
def stats(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    return [MentorStatsOut(**s.__dict__) for s in mentor_stats(db)]
