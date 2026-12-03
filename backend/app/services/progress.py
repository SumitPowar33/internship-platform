"""Which weeks of a program a student can see."""

from datetime import date

from app.models import Enrollment


def current_week(enrollment: Enrollment, total_weeks: int, today: date | None = None) -> int:
    """Week 1 starts on start_date; a new week unlocks every 7 days. 0 means nothing is open yet."""
    if enrollment.status not in ("active", "completed") or enrollment.start_date is None:
        return 0
    if enrollment.unlock_all or enrollment.status == "completed":
        return total_weeks
    days = ((today or date.today()) - enrollment.start_date).days
    if days < 0:
        return 0
    return min(days // 7 + 1, total_weeks)


def is_unlocked(enrollment: Enrollment, week_no: int, total_weeks: int, today: date | None = None) -> bool:
    return week_no <= current_week(enrollment, total_weeks, today)
