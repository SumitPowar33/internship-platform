"""Live class schedule. We keep only a join link (Google Meet, Zoom, Jitsi, Teams, Webex); no video hosting."""

from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_role
from app.models import Enrollment, LiveClass, Program, Track, User
from app.services.access import is_staff, started_enrollment
from app.services.audit import audit
from app.services.notify import notify_many

router = APIRouter(prefix="/api/live-classes", tags=["live"])

MEETING_HOSTS = ("meet.google.com", "zoom.us", ".zoom.us", "meet.jit.si", "teams.microsoft.com", "teams.live.com", ".webex.com")
JOIN_EARLY = timedelta(minutes=10)


def _meeting_link(url: str) -> str:
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    if u.scheme != "https" or u.username or u.password or not any(
        host == h or (h.startswith(".") and host.endswith(h)) for h in MEETING_HOSTS
    ):
        raise ValueError("Use an https link from Google Meet, Zoom, Jitsi, Teams or Webex")
    return url.strip()


class LiveClassIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    track_slug: str
    title: str = Field(min_length=3, max_length=150)
    description: str = Field("", max_length=1000)
    starts_at: datetime
    minutes: int = Field(60, ge=15, le=240)
    join_url: str = Field(max_length=500)

    _link = field_validator("join_url")(lambda cls, v: _meeting_link(v))

    @field_validator("starts_at")
    @classmethod
    def _future(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("Include a time zone")
        if v < datetime.now(timezone.utc) - timedelta(minutes=5):
            raise ValueError("Pick a time in the future")
        return v


class LiveClassOut(BaseModel):
    id: int
    track_slug: str
    track_title: str
    title: str
    description: str
    starts_at: datetime
    ends_at: datetime
    minutes: int
    host_name: str | None
    is_cancelled: bool
    state: str  # upcoming | open | ended | cancelled
    join_url: str | None  # only while the room is open (10 min before start until the end)


def _out(db: Session, c: LiveClass, user: User, now: datetime) -> LiveClassOut:
    track = db.get(Track, c.track_id)
    host = db.get(User, c.host_id) if c.host_id else None
    ends = c.starts_at + timedelta(minutes=c.minutes)
    if c.is_cancelled:
        state = "cancelled"
    elif now < c.starts_at - JOIN_EARLY:
        state = "upcoming"
    elif now <= ends:
        state = "open"
    else:
        state = "ended"
    show_link = state == "open" or (is_staff(user) and state == "upcoming")
    return LiveClassOut(id=c.id, track_slug=track.slug, track_title=track.title, title=c.title, description=c.description,
                        starts_at=c.starts_at, ends_at=ends, minutes=c.minutes, host_name=host.name if host else None,
                        is_cancelled=c.is_cancelled, state=state, join_url=c.join_url if show_link else None)


def _tracks_for(db: Session, user: User) -> list[int]:
    if is_staff(user):
        return list(db.scalars(select(Track.id)))
    return list(db.scalars(
        select(Program.track_id).join(Enrollment, Enrollment.program_id == Program.id)
        .where(Enrollment.user_id == user.id, Enrollment.status.in_(("active", "completed")))
    ))


@router.get("", response_model=list[LiveClassOut])
def schedule(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Classes from 1 day ago to 30 days ahead for the user's tracks."""
    now = datetime.now(timezone.utc)
    tracks = _tracks_for(db, user)
    if not tracks:
        return []
    rows = db.scalars(select(LiveClass).where(
        LiveClass.track_id.in_(tracks),
        LiveClass.starts_at >= now - timedelta(days=1), LiveClass.starts_at <= now + timedelta(days=30),
    ).order_by(LiveClass.starts_at)).all()
    return [_out(db, c, user, now) for c in rows]


@router.post("", response_model=LiveClassOut, status_code=status.HTTP_201_CREATED)
def create(data: LiveClassIn, user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    track = db.scalar(select(Track).where(Track.slug == data.track_slug))
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    c = LiveClass(track_id=track.id, title=data.title, description=data.description, starts_at=data.starts_at,
                  minutes=data.minutes, join_url=data.join_url, host_id=user.id)
    db.add(c)
    db.flush()
    students = db.scalars(
        select(Enrollment.user_id).join(Program, Program.id == Enrollment.program_id)
        .where(Program.track_id == track.id, Enrollment.status == "active").distinct()
    ).all()
    when = data.starts_at.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%a %d %b, %I:%M %p IST")
    notify_many(db, list(students), "live_class", f"Live class: {data.title}", when, link="/live",
                dedupe_key=f"live-{c.id}")
    audit(db, user, "live_class.create", "live_class", c.id)
    db.commit()
    return _out(db, c, user, datetime.now(timezone.utc))


@router.post("/{class_id}/cancel", response_model=LiveClassOut)
def cancel(class_id: int, user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    c = db.get(LiveClass, class_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Class not found")
    if user.role != "admin" and c.host_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the host or an admin can cancel")
    c.is_cancelled = True
    audit(db, user, "live_class.cancel", "live_class", c.id)
    db.commit()
    return _out(db, c, user, datetime.now(timezone.utc))
