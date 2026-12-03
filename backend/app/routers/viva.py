"""Own-your-code viva endpoints. One viva per submission; students answer once, within 15 minutes."""

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_role
from app.models import Enrollment, Submission, Task, User, Viva
from app.services.ai import AIProviderError
from app.services.repo import RepoError, fetch_repo_code, parse_github_url, pick_snippets
from app.services.viva import (
    GRACE_SECONDS,
    MAX_ANSWER_CHARS,
    QUESTION_COUNT,
    TIME_LIMIT_MINUTES,
    grade_answers,
    write_project_questions,
    write_questions,
)

router = APIRouter(prefix="/api/submissions", tags=["viva"])


class VivaQuestionOut(BaseModel):
    path: str
    start_line: int
    code: str
    question: str


class VivaOut(BaseModel):
    status: str
    mode: str  # code: questions on snippets of the repo; project: questions on the work itself
    note: str
    repo: str | None
    commit_sha: str | None
    time_limit_minutes: int = TIME_LIMIT_MINUTES
    expires_at: datetime | None
    questions: list[VivaQuestionOut]
    answers: list[str] | None
    ai_use: str | None
    ai_use_note: str
    # Draft AI score and notes: shown to mentors and admins only.
    ai_score: int | None = None
    ai_feedback: str | None = None


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    answers: list[str] = Field(min_length=1, max_length=QUESTION_COUNT)
    ai_use: Literal["none", "some", "most"]
    ai_use_note: str = Field(default="", max_length=600)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load(db: Session, submission_id: int, user: User) -> tuple[Submission, Enrollment, bool]:
    """Return the submission, its enrolment, and whether the caller is staff allowed to see it."""
    sub = db.get(Submission, submission_id)
    e = db.get(Enrollment, sub.enrollment_id) if sub else None
    if sub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found")
    if user.role == "admin" or (user.role == "mentor" and e.mentor_id == user.id):
        return sub, e, True
    if e.user_id == user.id:
        return sub, e, False
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found")


def _out(v: Viva, staff: bool) -> VivaOut:
    expires = v.started_at + timedelta(minutes=TIME_LIMIT_MINUTES) if v.status == "open" else None
    return VivaOut(
        status=v.status, mode="code" if v.commit_sha else "project", note=v.note, repo=v.repo, commit_sha=v.commit_sha, expires_at=expires,
        questions=[VivaQuestionOut(**q) for q in v.questions], answers=v.answers, ai_use=v.ai_use,
        ai_use_note=v.ai_use_note,
        ai_score=v.ai_score if staff else None, ai_feedback=v.ai_feedback if staff else None,
    )


@router.get("/{submission_id}/viva", response_model=VivaOut)
def get_viva(submission_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _, _, staff = _load(db, submission_id, user)
    v = db.query(Viva).filter(Viva.submission_id == submission_id).one_or_none()
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No viva yet")
    return _out(v, staff)


@router.post("/{submission_id}/viva/start", response_model=VivaOut)
def start_viva(submission_id: int, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    sub, _, staff = _load(db, submission_id, user)
    if staff:  # pragma: no cover - students are never staff
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed")
    if sub.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "The viva is only for work that is waiting for review")
    v = db.query(Viva).filter(Viva.submission_id == sub.id).one_or_none()
    if v is not None and v.status in ("open", "answered", "unsupported"):
        return _out(v, False)
    if v is not None:  # a failed attempt (GitHub was down): try again
        db.delete(v)
        db.flush()

    ref = parse_github_url(sub.url)
    task = db.get(Task, sub.task_id)

    def project_viva(note: str) -> Viva:
        questions = write_project_questions(task.title, task.brief, task.deliverables, sub.notes, sub.url)
        return Viva(submission_id=sub.id, status="open", questions=questions, note=note,
                    repo=ref.full_name if ref else None, started_at=_now())

    try:
        if ref is None:
            v = project_viva("Your link is not a GitHub repository, so these questions are about your project and how you built it.")
        else:
            try:
                sha, files = fetch_repo_code(ref)
                snippets = pick_snippets(files, QUESTION_COUNT)
                if not snippets:
                    raise RepoError("We could not find enough code to ask about.")
            except RepoError as exc:
                if exc.retry:
                    raise
                v = project_viva(f"{exc} So these questions are about your project instead.")
            else:
                v = Viva(submission_id=sub.id, status="open", questions=write_questions(snippets), repo=ref.full_name,
                         commit_sha=sha, started_at=_now())
                sub.commit_sha = sha
    except (RepoError, AIProviderError) as exc:
        msg = str(exc) if isinstance(exc, RepoError) else "The AI is not available right now. Try again soon."
        v = Viva(submission_id=sub.id, status="failed", questions=[], note=msg, repo=ref.full_name if ref else None)
    db.add(v)
    db.commit()
    db.refresh(v)
    return _out(v, False)


@router.post("/{submission_id}/viva/answer", response_model=VivaOut)
def answer_viva(
    submission_id: int, data: AnswerIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)
):
    sub, _, _ = _load(db, submission_id, user)
    v = db.query(Viva).filter(Viva.submission_id == sub.id).one_or_none()
    if v is None or v.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "There is no open viva for this submission")
    if _now() > v.started_at + timedelta(minutes=TIME_LIMIT_MINUTES, seconds=GRACE_SECONDS):
        raise HTTPException(status.HTTP_409_CONFLICT, "Time is over for this viva")
    if len(data.answers) != len(v.questions):
        raise HTTPException(422, f"Answer all {len(v.questions)} questions")
    if any(len(a) > MAX_ANSWER_CHARS for a in data.answers):
        raise HTTPException(422, f"Keep each answer under {MAX_ANSWER_CHARS} characters")
    try:
        grade = grade_answers(v.questions, data.answers)
    except AIProviderError:
        grade = None  # keep the answers; the mentor judges them without a draft
    v.answers = data.answers
    v.ai_use, v.ai_use_note = data.ai_use, data.ai_use_note
    v.ai_score = grade.score if grade else None
    v.ai_feedback = grade.feedback if grade else "The AI was not available; please judge the answers yourself."
    v.status, v.answered_at = "answered", _now()
    db.commit()
    db.refresh(v)
    return _out(v, False)
