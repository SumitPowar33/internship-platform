"""Virtual company sprints (F65): squads of 2-4 students, one GitHub repo, a ticket board,
pull requests and rotating peer review. The AI product manager only drafts tickets; the squad's
mentor (or an admin) decides which tickets go on the board.

Who sees a squad: its members, its mentor and admins. Everyone else gets 404.
"""

import re
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_role
from app.models import Enrollment, Program, Squad, SquadMember, SprintTicket, Task, Track, User
from app.routers.forum import display_name
from app.services.ai import AIProviderError
from app.services.audit import audit
from app.services.notify import notify
from app.services.repo import parse_github_url
from app.services.sprints import draft_tickets

router = APIRouter(prefix="/api/squads", tags=["squads"])

MIN_MEMBERS, MAX_MEMBERS = 2, 4


class SquadIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    track_slug: str
    name: str = Field(min_length=3, max_length=80)
    goal: str = Field("", max_length=1000)
    repo_url: str = Field(max_length=300)
    member_ids: list[int] = Field(min_length=MIN_MEMBERS, max_length=MAX_MEMBERS)
    ends_on: date | None = None

    @field_validator("repo_url")
    @classmethod
    def _repo(cls, v: str) -> str:
        ref = parse_github_url(v)
        if ref is None or ref.branch:
            raise ValueError("Use the squad's GitHub repository link, like https://github.com/team/project")
        return f"https://github.com/{ref.owner}/{ref.name}"


class TicketIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=150)
    body: str = Field("", max_length=2000)


class DraftIn(BaseModel):
    week_no: int = Field(ge=1, le=52)


class TicketPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["todo", "doing", "review"] | None = None
    take: bool | None = None  # True: assign to me, False: unassign me
    pr_url: str | None = Field(None, max_length=300)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    approve: bool
    note: str = Field("", max_length=2000)


class MemberOut(BaseModel):
    user_id: int
    name: str
    is_me: bool
    tickets_done: int
    reviews_done: int


class TicketOut(BaseModel):
    id: int
    title: str
    body: str
    status: str
    assignee: str | None
    assignee_id: int | None
    reviewer: str | None
    reviewer_id: int | None
    pr_url: str | None
    review_note: str


class SquadRow(BaseModel):
    id: int
    name: str
    track_title: str
    repo_url: str
    ends_on: date | None
    members: int
    done: int
    total: int


class SquadOut(SquadRow):
    goal: str
    mentor_name: str | None
    can_manage: bool
    member_list: list[MemberOut]
    tickets: list[TicketOut]


def _member_ids(db: Session, squad_id: int) -> list[int]:
    return list(db.scalars(select(SquadMember.user_id).where(SquadMember.squad_id == squad_id).order_by(SquadMember.user_id)))


def _can_manage(user: User, squad: Squad) -> bool:
    return user.role == "admin" or (user.role == "mentor" and squad.mentor_id == user.id)


def _squad(db: Session, user: User, squad_id: int) -> Squad:
    squad = db.get(Squad, squad_id)
    if squad is None or not (_can_manage(user, squad) or user.id in _member_ids(db, squad_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Squad not found")
    return squad


def _row(db: Session, s: Squad) -> SquadRow:
    counts = dict(db.execute(select(SprintTicket.status, func.count()).where(SprintTicket.squad_id == s.id)
                             .group_by(SprintTicket.status)).all())
    return SquadRow(id=s.id, name=s.name, track_title=db.get(Track, s.track_id).title, repo_url=s.repo_url, ends_on=s.ends_on,
                    members=len(_member_ids(db, s.id)), done=counts.get("done", 0), total=sum(counts.values()))


def _ticket_out(db: Session, t: SprintTicket) -> TicketOut:
    name = lambda uid: display_name(db.get(User, uid)) if uid else None  # noqa: E731
    return TicketOut(id=t.id, title=t.title, body=t.body, status=t.status, assignee=name(t.assignee_id),
                     assignee_id=t.assignee_id, reviewer=name(t.reviewer_id), reviewer_id=t.reviewer_id,
                     pr_url=t.pr_url, review_note=t.review_note)


def _out(db: Session, s: Squad, user: User) -> SquadOut:
    tickets = db.scalars(select(SprintTicket).where(SprintTicket.squad_id == s.id).order_by(SprintTicket.id)).all()
    members = []
    for uid in _member_ids(db, s.id):
        members.append(MemberOut(
            user_id=uid, name=display_name(db.get(User, uid)), is_me=uid == user.id,
            tickets_done=sum(1 for t in tickets if t.assignee_id == uid and t.status == "done"),
            reviews_done=sum(1 for t in tickets if t.reviewer_id == uid and t.reviewed_at is not None),
        ))
    mentor = db.get(User, s.mentor_id) if s.mentor_id else None
    return SquadOut(**_row(db, s).model_dump(), goal=s.goal, mentor_name=mentor.name if mentor else None,
                    can_manage=_can_manage(user, s), member_list=members, tickets=[_ticket_out(db, t) for t in tickets])


@router.get("", response_model=list[SquadRow])
def my_squads(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(Squad)
    if user.role == "mentor":
        q = q.where(Squad.mentor_id == user.id)
    elif user.role != "admin":
        q = q.join(SquadMember, SquadMember.squad_id == Squad.id).where(SquadMember.user_id == user.id)
    return [_row(db, s) for s in db.scalars(q.order_by(Squad.id.desc()))]


@router.post("", response_model=SquadOut, status_code=status.HTTP_201_CREATED)
def create_squad(data: SquadIn, user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    track = db.scalar(select(Track).where(Track.slug == data.track_slug))
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    ids = sorted(set(data.member_ids))
    if len(ids) < MIN_MEMBERS:
        raise HTTPException(422, f"A squad needs {MIN_MEMBERS} to {MAX_MEMBERS} different students")
    enrolled = set(db.scalars(
        select(Enrollment.user_id).join(Program, Program.id == Enrollment.program_id)
        .where(Program.track_id == track.id, Enrollment.status == "active", Enrollment.user_id.in_(ids))
    ))
    if enrolled != set(ids):
        raise HTTPException(422, "Every member must be a student with an active program in this track")
    squad = Squad(track_id=track.id, name=data.name, goal=data.goal, repo_url=data.repo_url, ends_on=data.ends_on,
                  mentor_id=user.id if user.role == "mentor" else None)
    db.add(squad)
    db.flush()
    for uid in ids:
        db.add(SquadMember(squad_id=squad.id, user_id=uid))
        notify(db, uid, "program_started", f"You joined squad {data.name}", "Open the board to pick your first ticket.",
               link=f"/squads/{squad.id}", dedupe_key=f"squad-{squad.id}")
    audit(db, user, "squad.create", "squad", squad.id)
    db.commit()
    return _out(db, squad, user)


@router.get("/{squad_id}", response_model=SquadOut)
def board(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _out(db, _squad(db, user, squad_id), user)


@router.post("/{squad_id}/tickets/draft", response_model=list[TicketIn])
def ai_draft(squad_id: int, data: DraftIn, user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    """The AI product manager drafts tickets from that week's task. Nothing is saved."""
    squad = _squad(db, user, squad_id)
    if not _can_manage(user, squad):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Squad not found")
    first = _member_ids(db, squad.id)[0]
    program_id = db.scalar(select(Enrollment.program_id).join(Program, Program.id == Enrollment.program_id)
                           .where(Enrollment.user_id == first, Program.track_id == squad.track_id)
                           .order_by(Enrollment.id.desc()).limit(1))
    task = db.scalar(select(Task).where(Task.program_id == program_id, Task.week_no == data.week_no))
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No task for that week")
    try:
        return draft_tickets(task.title, task.brief, task.deliverables, squad.goal)
    except AIProviderError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI is not available right now. Write tickets yourself or try again.") from None


@router.post("/{squad_id}/tickets", response_model=SquadOut, status_code=status.HTTP_201_CREATED)
def add_tickets(squad_id: int, data: list[TicketIn], user: User = Depends(require_role("mentor", "admin")),
                db: Session = Depends(get_db)):
    squad = _squad(db, user, squad_id)
    if not _can_manage(user, squad):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Squad not found")
    if not 1 <= len(data) <= 20:
        raise HTTPException(422, "Add 1 to 20 tickets at a time")
    for t in data:
        db.add(SprintTicket(squad_id=squad.id, title=t.title, body=t.body))
    db.commit()
    return _out(db, squad, user)


def _pr_in_repo(url: str, repo_url: str) -> bool:
    return re.fullmatch(re.escape(repo_url) + r"/pull/\d{1,7}", url.strip().rstrip("/"), re.I) is not None


def _pick_reviewer(db: Session, squad_id: int, author_id: int) -> int | None:
    """Rotate reviews: the member (not the author) with the fewest reviews so far."""
    others = [uid for uid in _member_ids(db, squad_id) if uid != author_id]
    if not others:
        return None
    load = dict(db.execute(select(SprintTicket.reviewer_id, func.count()).where(
        SprintTicket.squad_id == squad_id, SprintTicket.reviewer_id.in_(others)).group_by(SprintTicket.reviewer_id)).all())
    return min(others, key=lambda uid: (load.get(uid, 0), uid))


def _ticket(db: Session, squad: Squad, ticket_id: int) -> SprintTicket:
    t = db.get(SprintTicket, ticket_id)
    if t is None or t.squad_id != squad.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    return t


@router.patch("/{squad_id}/tickets/{ticket_id}", response_model=SquadOut)
def move_ticket(squad_id: int, ticket_id: int, data: TicketPatch, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    squad = _squad(db, user, squad_id)
    t = _ticket(db, squad, ticket_id)
    member = user.id in _member_ids(db, squad.id)
    if t.status == "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "This ticket is done")
    if data.take is not None:
        if not member:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only squad members take tickets")
        if data.take:
            if t.assignee_id not in (None, user.id):
                raise HTTPException(status.HTTP_409_CONFLICT, "Someone else is on this ticket")
            t.assignee_id = user.id
        elif t.assignee_id == user.id:
            t.assignee_id, t.status = None, "todo"
    if data.pr_url is not None:
        if t.assignee_id != user.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the person on this ticket can link the pull request")
        if not _pr_in_repo(data.pr_url, squad.repo_url):
            raise HTTPException(422, f"Link a pull request in {squad.repo_url}")
        t.pr_url = data.pr_url.strip().rstrip("/")
    if data.status is not None:
        if t.assignee_id != user.id and not _can_manage(user, squad):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Take the ticket first")
        if data.status == "review":
            if not t.pr_url:
                raise HTTPException(422, "Link the pull request before asking for review")
            keep = t.reviewer_id and t.reviewer_id != t.assignee_id and t.reviewer_id in _member_ids(db, squad.id)
            t.reviewer_id = t.reviewer_id if keep else _pick_reviewer(db, squad.id, t.assignee_id)  # same reviewer on re-review
            t.reviewed_at = None
            if t.reviewer_id:
                notify(db, t.reviewer_id, "feedback_received", f"Review a pull request: {t.title}", squad.name,
                       link=f"/squads/{squad.id}", dedupe_key=f"ticket-review-{t.id}-{datetime.now(timezone.utc):%Y%m%d%H%M}")
        t.status = data.status
    db.commit()
    return _out(db, squad, user)


@router.post("/{squad_id}/tickets/{ticket_id}/review", response_model=SquadOut)
def review(squad_id: int, ticket_id: int, data: ReviewIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad = _squad(db, user, squad_id)
    t = _ticket(db, squad, ticket_id)
    if t.status != "review":
        raise HTTPException(status.HTTP_409_CONFLICT, "This ticket is not waiting for review")
    if user.id != t.reviewer_id and not _can_manage(user, squad):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not the reviewer of this ticket")
    if not data.approve and len(data.note) < 10:
        raise HTTPException(422, "Say what to change (at least 10 characters)")
    t.status = "done" if data.approve else "doing"
    t.review_note = data.note
    if user.id == t.reviewer_id:
        t.reviewed_at = datetime.now(timezone.utc)
    if t.assignee_id:
        notify(db, t.assignee_id, "feedback_received" if data.approve else "changes_requested",
               f"{'Approved' if data.approve else 'Changes requested'}: {t.title}", data.note[:200],
               link=f"/squads/{squad.id}", dedupe_key=f"ticket-result-{t.id}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}")
    db.commit()
    return _out(db, squad, user)
