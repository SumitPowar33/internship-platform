"""Students rate weekly tasks and resources 1-5; admins see what needs improving."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import Enrollment, Program, Rating, Resource, Task, Track, User
from app.routers.resources import _visible_to
from app.services.progress import current_week

router = APIRouter(prefix="/api", tags=["ratings"])

Kind = Literal["task", "resource"]


class RatingIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Kind
    target_id: int
    stars: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=300)


class RatingOut(BaseModel):
    kind: str
    target_id: int
    stars: int
    comment: str


class RatingSummary(BaseModel):
    kind: str
    target_id: int
    title: str
    track: str
    week_no: int | None
    average: float
    count: int
    low_count: int  # 1 or 2 stars
    comments: list[str]


def _check_task(db: Session, user: User, task_id: int) -> None:
    row = db.execute(
        select(Enrollment, Program).join(Program, Program.id == Enrollment.program_id)
        .join(Task, Task.program_id == Program.id)
        .where(Task.id == task_id, Enrollment.user_id == user.id, Enrollment.status.in_(("active", "completed")))
    ).first()
    task = db.get(Task, task_id)
    if row is None or task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    e, p = row
    if not e.unlock_all and task.week_no > current_week(e, p.total_weeks):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")


@router.put("/ratings", response_model=RatingOut)
def rate(data: RatingIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    if data.kind == "task":
        _check_task(db, user, data.target_id)
    else:
        _visible_to(db, user, data.target_id)
    r = db.scalar(select(Rating).where(Rating.user_id == user.id, Rating.kind == data.kind,
                                       Rating.target_id == data.target_id))
    if r is None:
        r = Rating(user_id=user.id, kind=data.kind, target_id=data.target_id)
        db.add(r)
    r.stars, r.comment = data.stars, " ".join(data.comment.split())
    db.commit()
    return RatingOut(kind=r.kind, target_id=r.target_id, stars=r.stars, comment=r.comment)


@router.get("/ratings/me", response_model=list[RatingOut])
def my_ratings(kind: Kind = Query(...), user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Rating).where(Rating.user_id == user.id, Rating.kind == kind))
    return [RatingOut(kind=r.kind, target_id=r.target_id, stars=r.stars, comment=r.comment) for r in rows]


@router.get("/admin/ratings", response_model=list[RatingSummary])
def rating_summary(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    """Lowest-rated items first, so the content team knows what to fix. Comments are anonymous."""
    out: list[RatingSummary] = []
    agg = db.execute(
        select(Rating.kind, Rating.target_id, func.avg(Rating.stars), func.count(),
               func.count().filter(Rating.stars <= 2))
        .group_by(Rating.kind, Rating.target_id)
    ).all()
    for kind, target_id, avg, count, low in agg:
        if kind == "task":
            t = db.get(Task, target_id)
            if t is None:
                continue
            track = db.get(Track, db.get(Program, t.program_id).track_id)
            title, week = t.title, t.week_no
        else:
            res = db.get(Resource, target_id)
            if res is None:
                continue
            track, title, week = db.get(Track, res.track_id), res.title, res.week_no
        comments = db.scalars(select(Rating.comment).where(Rating.kind == kind, Rating.target_id == target_id,
                                                           Rating.comment != "").order_by(Rating.id.desc()).limit(5))
        out.append(RatingSummary(kind=kind, target_id=target_id, title=title, track=track.title, week_no=week,
                                 average=round(float(avg), 2), count=count, low_count=low, comments=list(comments)))
    return sorted(out, key=lambda r: (r.average, -r.count))
