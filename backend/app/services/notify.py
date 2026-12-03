"""Create in-app notifications. The caller commits.

A `dedupe_key` makes a notice idempotent per user (for example one "week 3 unlocked" per enrolment).
"""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Enrollment, Notification, Program, Track, User
from app.services import push
from app.services.progress import current_week


def notify(
    db: Session, user_id: int, kind: str, title: str, body: str = "", link: str = "",
    dedupe_key: str | None = None,
) -> None:
    stmt = insert(Notification).values(
        user_id=user_id, kind=kind, title=title[:200], body=body, link=link, dedupe_key=dedupe_key
    )
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(constraint="uq_notifications_dedupe")
    created = db.execute(stmt.returning(Notification.user_id)).scalars().all()
    push.queue(db, list(created), title, body, link)


def notify_many(db: Session, user_ids: list[int], kind: str, title: str, body: str = "", link: str = "",
                dedupe_key: str | None = None) -> None:
    if not user_ids:
        return
    stmt = insert(Notification).values([
        {"user_id": uid, "kind": kind, "title": title[:200], "body": body, "link": link, "dedupe_key": dedupe_key}
        for uid in user_ids
    ])
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(constraint="uq_notifications_dedupe")
    created = db.execute(stmt.returning(Notification.user_id)).scalars().all()
    push.queue(db, list(created), title, body, link)


def ensure_week_unlock_notices(db: Session, user: User) -> None:
    """Weeks unlock with time, not with a request, so notices are created when the user next checks."""
    rows = db.execute(
        select(Enrollment, Program, Track.title)
        .join(Program, Program.id == Enrollment.program_id)
        .join(Track, Track.id == Program.track_id)
        .where(Enrollment.user_id == user.id, Enrollment.status == "active")
    ).all()
    for e, program, track_title in rows:
        if e.unlock_all:  # every week opened at once (testing): no weekly notices
            continue
        week = current_week(e, program.total_weeks)
        if week >= 2:
            notify(db, user.id, "week_unlocked", f"Week {week} is open",
                   f"Your {track_title} task for week {week} is ready.",
                   link=f"/learn/{e.id}", dedupe_key=f"week:{e.id}:{week}")
