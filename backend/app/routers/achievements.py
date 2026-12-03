"""XP, streak and badges for the signed-in student (motivation only, nothing to buy or win)."""

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import User
from app.services.gamification import summary

router = APIRouter(prefix="/api/me", tags=["achievements"])


class BadgeOut(BaseModel):
    key: str
    title: str
    how: str
    earned: bool


class EventOut(BaseModel):
    at: datetime
    xp: int
    label: str


class AchievementsOut(BaseModel):
    xp: int
    level: int
    level_xp: int
    next_level_xp: int
    streak: int
    longest_streak: int
    active_today: bool
    last_7_days: list[bool]
    badges: list[BadgeOut]
    recent: list[EventOut]


@router.get("/achievements", response_model=AchievementsOut)
def my_achievements(user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    s = summary(db, user.id)
    fields = {k: v for k, v in s.__dict__.items() if k != "last_active"}
    return AchievementsOut(**{**fields, "recent": [e.__dict__ for e in s.recent]})
