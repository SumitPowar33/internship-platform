"""Shared access checks."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Enrollment, Program, User


def started_enrollment(db: Session, user: User, track_id: int) -> tuple[Enrollment, Program] | None:
    """The user's newest active or completed enrolment in a track, or None."""
    row = db.execute(
        select(Enrollment, Program)
        .join(Program, Program.id == Enrollment.program_id)
        .where(Enrollment.user_id == user.id, Program.track_id == track_id,
               Enrollment.status.in_(("active", "completed")))
        .order_by(Enrollment.id.desc())
        .limit(1)
    ).first()
    return (row[0], row[1]) if row else None


def is_staff(user: User) -> bool:
    return user.role in ("mentor", "admin")
