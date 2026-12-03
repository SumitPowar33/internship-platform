"""Doubt forum per track: questions, answers, upvotes, an accepted answer.

Who can see a track's forum: students with an active or completed enrolment in it, mentors and
admins. Students are shown as first name + initial (minimal personal data). The question's
author, a mentor or an admin can mark one answer as the accepted one; staff can hide posts.
Each user can post at most POSTS_PER_DAY questions and answers in 24 hours.
"""

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_role
from app.models import ForumAnswer, ForumQuestion, ForumVote, Track, User
from app.services.access import is_staff, started_enrollment
from app.services.audit import audit
from app.services.notify import notify

router = APIRouter(prefix="/api/forum", tags=["forum"])

POSTS_PER_DAY = 20
Kind = Literal["question", "answer"]


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    track_slug: str
    week_no: int | None = Field(None, ge=1, le=52)
    title: str = Field(min_length=10, max_length=150)
    body: str = Field(min_length=10, max_length=4000)


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body: str = Field(min_length=5, max_length=4000)


class AcceptIn(BaseModel):
    answer_id: int | None  # None removes the mark


class Author(BaseModel):
    name: str
    role: str
    is_me: bool


class QuestionRow(BaseModel):
    id: int
    track_slug: str
    week_no: int | None
    title: str
    author: Author
    created_at: datetime
    votes: int
    my_vote: bool
    answers: int
    answered: bool  # has an accepted answer


class AnswerOut(BaseModel):
    id: int
    body: str
    author: Author
    created_at: datetime
    votes: int
    my_vote: bool
    accepted: bool


class QuestionOut(QuestionRow):
    body: str
    can_accept: bool
    answer_list: list[AnswerOut]


def display_name(user: User) -> str:
    if user.role != "student":
        return user.name
    parts = user.name.split()
    return parts[0] + (f" {parts[-1][0]}." if len(parts) > 1 else "")


def _author(db: Session, user_id: int, me: User) -> Author:
    u = db.get(User, user_id)
    return Author(name=display_name(u), role=u.role, is_me=u.id == me.id)


def _track_for(db: Session, user: User, slug: str) -> Track:
    track = db.scalar(select(Track).where(Track.slug == slug))
    if track is None or not (is_staff(user) or started_enrollment(db, user, track.id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Forum not found")
    return track


def _question(db: Session, user: User, qid: int) -> ForumQuestion:
    q = db.get(ForumQuestion, qid)
    if q is None or (q.is_hidden and not is_staff(user)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    if not (is_staff(user) or started_enrollment(db, user, q.track_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    return q


def _check_daily_limit(db: Session, user: User) -> None:
    since = datetime.now(timezone.utc) - timedelta(days=1)
    n = (db.scalar(select(func.count()).select_from(ForumQuestion).where(ForumQuestion.user_id == user.id,
                                                                        ForumQuestion.created_at > since))
         + db.scalar(select(func.count()).select_from(ForumAnswer).where(ForumAnswer.user_id == user.id,
                                                                         ForumAnswer.created_at > since)))
    if n >= POSTS_PER_DAY:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, f"You can post {POSTS_PER_DAY} times a day. Try again tomorrow.")


def _votes(db: Session, kind: str, ids: list[int], me: User) -> tuple[dict[int, int], set[int]]:
    if not ids:
        return {}, set()
    counts = dict(db.execute(select(ForumVote.target_id, func.count()).where(
        ForumVote.kind == kind, ForumVote.target_id.in_(ids)).group_by(ForumVote.target_id)).all())
    mine = set(db.scalars(select(ForumVote.target_id).where(
        ForumVote.kind == kind, ForumVote.target_id.in_(ids), ForumVote.user_id == me.id)))
    return counts, mine


def _row(db: Session, q: ForumQuestion, track: Track, me: User, counts, mine, answers: int) -> QuestionRow:
    return QuestionRow(id=q.id, track_slug=track.slug, week_no=q.week_no, title=q.title, author=_author(db, q.user_id, me),
                       created_at=q.created_at, votes=counts.get(q.id, 0), my_vote=q.id in mine, answers=answers,
                       answered=q.accepted_answer_id is not None)


@router.get("/questions", response_model=list[QuestionRow])
def list_questions(
    track_slug: str, sort: Literal["new", "top", "unanswered"] = "new", q: str = Query("", max_length=100),
    week_no: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    track = _track_for(db, user, track_slug)
    stmt = select(ForumQuestion).where(ForumQuestion.track_id == track.id)
    if not is_staff(user):
        stmt = stmt.where(ForumQuestion.is_hidden.is_(False))
    if week_no:
        stmt = stmt.where(ForumQuestion.week_no == week_no)
    if q.strip():
        like = f"%{q.strip().replace('%', '').replace('_', '')}%"
        stmt = stmt.where(or_(ForumQuestion.title.ilike(like), ForumQuestion.body.ilike(like)))
    if sort == "unanswered":
        stmt = stmt.where(ForumQuestion.accepted_answer_id.is_(None))
    questions = db.scalars(stmt.order_by(ForumQuestion.id.desc()).limit(200)).all()
    ids = [x.id for x in questions]
    counts, mine = _votes(db, "question", ids, user)
    answer_counts = dict(db.execute(select(ForumAnswer.question_id, func.count()).where(
        ForumAnswer.question_id.in_(ids), ForumAnswer.is_hidden.is_(False)).group_by(ForumAnswer.question_id)).all()) if ids else {}
    rows = [_row(db, x, track, user, counts, mine, answer_counts.get(x.id, 0)) for x in questions]
    if sort == "top":
        rows.sort(key=lambda r: (-r.votes, -r.id))
    elif sort == "unanswered":
        rows.sort(key=lambda r: (r.answers > 0, -r.id))
    return rows[:50]


@router.post("/questions", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def ask(data: QuestionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    track = _track_for(db, user, data.track_slug)
    _check_daily_limit(db, user)
    q = ForumQuestion(user_id=user.id, track_id=track.id, week_no=data.week_no, title=data.title, body=data.body)
    db.add(q)
    db.commit()
    return get_question(q.id, user, db)


@router.get("/questions/{qid}", response_model=QuestionOut)
def get_question(qid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = _question(db, user, qid)
    track = db.get(Track, q.track_id)
    stmt = select(ForumAnswer).where(ForumAnswer.question_id == q.id)
    if not is_staff(user):
        stmt = stmt.where(ForumAnswer.is_hidden.is_(False))
    answers = db.scalars(stmt.order_by(ForumAnswer.id)).all()
    a_counts, a_mine = _votes(db, "answer", [a.id for a in answers], user)
    q_counts, q_mine = _votes(db, "question", [q.id], user)
    answer_list = [AnswerOut(id=a.id, body=a.body, author=_author(db, a.user_id, user), created_at=a.created_at,
                             votes=a_counts.get(a.id, 0), my_vote=a.id in a_mine, accepted=a.id == q.accepted_answer_id)
                   for a in answers]
    answer_list.sort(key=lambda a: (not a.accepted, -a.votes, a.id))
    row = _row(db, q, track, user, q_counts, q_mine, len(answers))
    return QuestionOut(**row.model_dump(), body=q.body, can_accept=q.user_id == user.id or is_staff(user),
                       answer_list=answer_list)


@router.post("/questions/{qid}/answers", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def answer(qid: int, data: AnswerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = _question(db, user, qid)
    _check_daily_limit(db, user)
    db.add(ForumAnswer(question_id=q.id, user_id=user.id, body=data.body))
    if q.user_id != user.id:
        notify(db, q.user_id, "forum_answer", "New answer to your question", q.title,
               link=f"/forum/{q.id}", dedupe_key=f"forum-answer-{q.id}-{datetime.now(timezone.utc):%Y%m%d%H}")
    db.commit()
    return get_question(q.id, user, db)


@router.post("/questions/{qid}/accept", response_model=QuestionOut)
def accept(qid: int, data: AcceptIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = _question(db, user, qid)
    if not (q.user_id == user.id or is_staff(user)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the person who asked, or a mentor, can mark the answer")
    if data.answer_id is not None:
        a = db.get(ForumAnswer, data.answer_id)
        if a is None or a.question_id != q.id or a.is_hidden:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    q.accepted_answer_id = data.answer_id
    db.commit()
    return get_question(q.id, user, db)


def _target(db: Session, user: User, kind: Kind, target_id: int):
    if kind == "question":
        return _question(db, user, target_id)
    a = db.get(ForumAnswer, target_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    _question(db, user, a.question_id)
    if a.is_hidden and not is_staff(user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    return a


@router.put("/{kind}s/{target_id}/vote", status_code=status.HTTP_204_NO_CONTENT)
def upvote(kind: Kind, target_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = _target(db, user, kind, target_id)
    if t.user_id == user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot upvote your own post")
    db.add(ForumVote(user_id=user.id, kind=kind, target_id=target_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # already voted: same result
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{kind}s/{target_id}/vote", status_code=status.HTTP_204_NO_CONTENT)
def remove_vote(kind: Kind, target_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _target(db, user, kind, target_id)
    v = db.scalar(select(ForumVote).where(ForumVote.user_id == user.id, ForumVote.kind == kind,
                                          ForumVote.target_id == target_id))
    if v:
        db.delete(v)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{kind}s/{target_id}/hide", status_code=status.HTTP_204_NO_CONTENT)
def hide(kind: Kind, target_id: int, hidden: bool = True, user: User = Depends(require_role("mentor", "admin")),
         db: Session = Depends(get_db)):
    t = _target(db, user, kind, target_id)
    t.is_hidden = hidden
    if kind == "answer" and hidden:
        q = db.get(ForumQuestion, t.question_id)
        if q.accepted_answer_id == t.id:
            q.accepted_answer_id = None
    audit(db, user, f"forum.{'hide' if hidden else 'unhide'}", f"forum_{kind}", target_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
