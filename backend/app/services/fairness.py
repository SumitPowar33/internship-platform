"""Grading fairness: sample about 5% of reviews for a blind second review by another mentor,
and work out per-mentor stats for admins (volume, average score, turnaround, leniency).
"""

import random
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import FairnessCheck, Submission, User

SAMPLE_RATE = 0.05
LENIENT_GAP = 1.5  # average points above the second reviewer
MIN_CHECKS_FOR_LABEL = 3

_rng = random.Random()


def maybe_sample(db: Session, sub: Submission, reviewer: User, rng: random.Random | None = None) -> FairnessCheck | None:
    """Call after a review is saved. Picks a different mentor with the fewest open checks."""
    if sub.score is None or (rng or _rng).random() >= SAMPLE_RATE:
        return None
    if db.scalar(select(FairnessCheck.id).where(FairnessCheck.submission_id == sub.id)):
        return None
    open_load = (select(FairnessCheck.second_mentor_id, func.count().label("n"))
                 .where(FairnessCheck.done_at.is_(None)).group_by(FairnessCheck.second_mentor_id).subquery())
    second = db.execute(
        select(User.id).outerjoin(open_load, open_load.c.second_mentor_id == User.id)
        .where(User.role == "mentor", User.is_active.is_(True), User.id != reviewer.id)
        .order_by(func.coalesce(open_load.c.n, 0), User.id).limit(1)
    ).scalar()
    if second is None:
        return None
    check = FairnessCheck(submission_id=sub.id, first_mentor_id=reviewer.id, first_score=sub.score, second_mentor_id=second)
    db.add(check)
    return check


@dataclass
class MentorStats:
    mentor_id: int
    name: str
    reviews: int
    average_score: float | None
    changes_rate: float | None  # share of reviews that asked for changes
    median_hours: float | None  # submit -> review
    checks_done: int
    average_gap: float | None  # first score minus blind second score
    label: str  # consistent | lenient | harsh | not enough data


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    v = sorted(values)
    mid = len(v) // 2
    return v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2


def mentor_stats(db: Session) -> list[MentorStats]:
    out = []
    for m in db.scalars(select(User).where(User.role == "mentor").order_by(User.name)):
        subs = db.scalars(select(Submission).where(Submission.reviewed_by == m.id, Submission.reviewed_at.is_not(None))).all()
        scores = [s.score for s in subs if s.score is not None]
        hours = [(s.reviewed_at - s.created_at).total_seconds() / 3600 for s in subs]
        checks = db.scalars(select(FairnessCheck).where(FairnessCheck.first_mentor_id == m.id,
                                                        FairnessCheck.second_score.is_not(None))).all()
        gap = round(sum(c.first_score - c.second_score for c in checks) / len(checks), 2) if checks else None
        if len(checks) < MIN_CHECKS_FOR_LABEL:
            label = "not enough data"
        elif gap >= LENIENT_GAP:
            label = "lenient"
        elif gap <= -LENIENT_GAP:
            label = "harsh"
        else:
            label = "consistent"
        median = _median(hours)
        out.append(MentorStats(
            mentor_id=m.id, name=m.name, reviews=len(subs),
            average_score=round(sum(scores) / len(scores), 2) if scores else None,
            changes_rate=round(sum(1 for s in subs if s.status == "changes_requested") / len(subs), 2) if subs else None,
            median_hours=round(median, 1) if median is not None else None,
            checks_done=len(checks), average_gap=gap, label=label,
        ))
    return out
