"""Public project portfolio at /p/<handle>.

Off by default; the student turns it on and picks a handle. The public page shows only
approved, mentor-reviewed work and valid certificates: no email, date of birth, guardian data,
mentor feedback text or AI chats. Students under 18 are shown by first name only.
"""

import re
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import Certificate, Enrollment, Program, Submission, Task, Track, User, Viva
from app.ratelimit import LoginLimiter
from app.services import portfolio_qa
from app.services.ai import AIProviderError
from app.schemas.auth import age_on
from app.services.audit import audit

router = APIRouter(prefix="/api", tags=["portfolio"])

HANDLE_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,28}[a-z0-9])$")
RESERVED = {"admin", "api", "app", "help", "internforge", "login", "mentor", "p", "root", "staff", "support",
            "verify", "www"}


class PortfolioSettings(BaseModel):
    public: bool
    handle: str | None = None
    headline: str = Field("", max_length=140)
    chat: bool = False  # let visitors ask an AI about my verified work (needs public)

    @field_validator("handle")
    @classmethod
    def _handle(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        v = v.strip().lower()
        if not HANDLE_RE.match(v) or "--" in v:
            raise ValueError("Use 3–30 lowercase letters, numbers or single dashes")
        if v in RESERVED:
            raise ValueError("That handle is reserved")
        return v

    @field_validator("headline")
    @classmethod
    def _headline(cls, v: str) -> str:
        return " ".join(v.split())


class ProjectOut(BaseModel):
    track: str
    week: int
    title: str
    url: str
    score: int | None
    reviewed_on: date | None
    viva: str | None  # code | project | None


class CertOut(BaseModel):
    code: str
    track: str
    months: int
    issued_on: date


class PortfolioOut(BaseModel):
    handle: str
    name: str
    headline: str
    projects: list[ProjectOut]
    certificates: list[CertOut]
    chat_enabled: bool = False
    note: str = ("Projects listed here were reviewed and approved by an InternForge mentor. "
                 "Certificates are for an Online Project Training Program, not a job or placement.")


def public_name(user: User, today: date | None = None) -> str:
    today = today or date.today()
    if user.dob and age_on(user.dob, today) < 18:
        return user.name.split()[0]
    return user.name


def _settings(u: User) -> PortfolioSettings:
    return PortfolioSettings(public=u.portfolio_public, handle=u.portfolio_handle, headline=u.portfolio_headline,
                             chat=u.portfolio_chat)


@router.get("/me/portfolio", response_model=PortfolioSettings)
def get_settings(user: User = Depends(require_role("student"))):
    return _settings(user)


@router.put("/me/portfolio", response_model=PortfolioSettings)
def put_settings(data: PortfolioSettings, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    if data.public and not (data.handle or user.portfolio_handle):
        raise HTTPException(422, "Pick a handle before making your portfolio public")
    if data.handle:
        user.portfolio_handle = data.handle
    user.portfolio_public = data.public
    user.portfolio_headline = data.headline
    user.portfolio_chat = data.chat and data.public
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That handle is taken") from None
    audit(db, user, "portfolio.update", "user", user.id)
    db.commit()
    return _settings(user)


def _iso_date(dt: datetime | None) -> date | None:
    return dt.date() if dt else None


def _public_user(db: Session, handle: str) -> User:
    user = db.scalar(select(User).where(User.portfolio_handle == handle.lower()))
    if user is None or not user.portfolio_public or not user.is_active or user.role != "student":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No public portfolio with this name")
    return user


@router.get("/public/portfolio/{handle}", response_model=PortfolioOut)
def public_portfolio(handle: str, db: Session = Depends(get_db)):
    user = _public_user(db, handle)
    rows = db.execute(
        select(Submission, Task, Track, Viva)
        .join(Enrollment, Enrollment.id == Submission.enrollment_id)
        .join(Task, Task.id == Submission.task_id)
        .join(Program, Program.id == Task.program_id)
        .join(Track, Track.id == Program.track_id)
        .outerjoin(Viva, (Viva.submission_id == Submission.id) & (Viva.status == "answered"))
        .where(Enrollment.user_id == user.id, Submission.status == "approved")
        .order_by(Track.title, Task.week_no, Submission.id.desc())
    ).all()
    seen: set[int] = set()
    projects = []
    for sub, task, track, viva in rows:
        if task.id in seen:
            continue
        seen.add(task.id)
        projects.append(ProjectOut(
            track=track.title, week=task.week_no, title=task.title, url=sub.url, score=sub.score,
            reviewed_on=_iso_date(sub.reviewed_at), viva=("code" if viva.commit_sha else "project") if viva else None,
        ))
    certs = db.execute(
        select(Certificate, Program, Track)
        .join(Enrollment, Enrollment.id == Certificate.enrollment_id)
        .join(Program, Program.id == Enrollment.program_id)
        .join(Track, Track.id == Program.track_id)
        .where(Enrollment.user_id == user.id, Certificate.revoked.is_(False))
        .order_by(Certificate.issued_at.desc())
    ).all()
    return PortfolioOut(
        handle=user.portfolio_handle, name=public_name(user), headline=user.portfolio_headline,
        projects=projects,
        certificates=[CertOut(code=c.code, track=t.title, months=p.months, issued_on=c.issued_at.date()) for c, p, t in certs],
        chat_enabled=user.portfolio_chat,
    )


# visitors are anonymous, so limit by IP per portfolio and by portfolio per day
ask_per_ip = LoginLimiter(max_failures=10, window=60 * 60)
ask_per_portfolio = LoginLimiter(max_failures=200, window=24 * 60 * 60)


class AskIn(BaseModel):
    question: str = Field(min_length=5, max_length=300)


class CitedOut(BaseModel):
    id: str
    title: str
    url: str | None
    commit: str | None


class AskOut(BaseModel):
    answer: str
    sources: list[CitedOut]
    note: str = "AI answer based only on mentor-reviewed work. Check the linked projects yourself."


@router.post("/public/portfolio/{handle}/ask", response_model=AskOut)
def ask_portfolio(handle: str, data: AskIn, request: Request, db: Session = Depends(get_db)):
    user = _public_user(db, handle)
    if not user.portfolio_chat:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This portfolio does not take questions")
    ip = request.client.host if request.client else "unknown"
    key = user.portfolio_handle
    if ask_per_ip.is_blocked(ip, key) or ask_per_portfolio.is_blocked("*", key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many questions. Try again later.")
    ask_per_ip.record_failure(ip, key)
    ask_per_portfolio.record_failure("*", key)
    try:
        text, cited = portfolio_qa.answer(data.question, portfolio_qa.build_sources(db, user))
    except AIProviderError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI is not available right now.") from None
    return AskOut(answer=text, sources=[CitedOut(id=s.id, title=s.title, url=s.url, commit=s.commit) for s in cited])
