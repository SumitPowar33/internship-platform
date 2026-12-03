"""Adaptive tasks (F72): skill scores per student, a suggested alternative for an upcoming week,
and mentor-approved swaps. The AI only drafts; nothing changes for the student until a mentor saves it.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import Enrollment, Program, Submission, Task, TaskSwap, User
from app.routers.mentor_progress import _visible
from app.services.ai import AIProviderError
from app.services.audit import audit
from app.services.notify import notify
from app.services.progress import current_week
from app.services.skills import SKILLS, draft_alternative, skill_scores, task_skills, weakest

router = APIRouter(prefix="/api", tags=["adaptive"])


class SkillOut(BaseModel):
    skill: str
    score: float | None
    tasks: int
    evidence: list[str]


class Suggestion(BaseModel):
    week_no: int
    task_id: int
    task_title: str
    skill: str
    reason: str


class SwapIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=200)
    brief: str = Field(min_length=10, max_length=4000)
    deliverables: str = Field("", max_length=2000)
    reason: str = Field("", max_length=300)
    skill: str = Field("", max_length=60)


class SwapOut(SwapIn):
    week_no: int
    task_id: int


class SkillsOut(BaseModel):
    skills: list[SkillOut]
    suggestion: Suggestion | None
    swaps: list[SwapOut]


def _enrollment(db: Session, user: User, eid: int) -> Enrollment:
    e = db.scalar(_visible(db, user).where(Enrollment.id == eid))
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found")
    return e


def _upcoming(db: Session, e: Enrollment) -> list[Task]:
    """Weeks from the current one onward that have no submission yet."""
    program = db.get(Program, e.program_id)
    now = current_week(e, program.total_weeks)
    submitted = set(db.scalars(select(Submission.task_id).where(Submission.enrollment_id == e.id)))
    return [t for t in db.scalars(select(Task).where(Task.program_id == program.id, Task.week_no >= now).order_by(Task.week_no))
            if t.id not in submitted]


def _swaps(db: Session, e: Enrollment) -> list[SwapOut]:
    rows = db.execute(select(TaskSwap, Task).join(Task, Task.id == TaskSwap.task_id)
                      .where(TaskSwap.enrollment_id == e.id).order_by(Task.week_no)).all()
    return [SwapOut(week_no=t.week_no, task_id=t.id, title=s.title, brief=s.brief, deliverables=s.deliverables,
                    reason=s.reason, skill=s.skill) for s, t in rows]


@router.get("/mentor/students/{eid}/skills", response_model=SkillsOut)
def student_skills(eid: int, user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    e = _enrollment(db, user, eid)
    scores = skill_scores(db, e)
    suggestion = None
    swapped = {s.task_id for s in _swaps(db, e)}
    for task in _upcoming(db, e):
        if task.id in swapped:
            continue
        weak = weakest(scores)
        if weak:
            in_task = weak.skill in task_skills(task)
            suggestion = Suggestion(
                week_no=task.week_no, task_id=task.id, task_title=task.title, skill=weak.skill,
                reason=f"{weak.skill} is the weakest skill so far ({weak.score}/10 over {weak.tasks} task"
                       f"{'s' if weak.tasks != 1 else ''}){'' if in_task else '; this week does not practise it yet'}.",
            )
        break
    return SkillsOut(skills=[SkillOut(**s.__dict__) for s in scores], suggestion=suggestion, swaps=_swaps(db, e))


class AdaptIn(BaseModel):
    week_no: int = Field(ge=1, le=52)
    skill: str


@router.post("/mentor/students/{eid}/adapt", response_model=SwapOut)
def draft(eid: int, data: AdaptIn, user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    e = _enrollment(db, user, eid)
    if data.skill not in SKILLS:
        raise HTTPException(422, "Unknown skill")
    task = next((t for t in _upcoming(db, e) if t.week_no == data.week_no), None)
    if task is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That week has started or already has a submission")
    try:
        alt = draft_alternative(task, data.skill)
    except AIProviderError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI is not available right now. Write the change yourself.") from None
    return SwapOut(week_no=task.week_no, task_id=task.id, reason=f"More practice in {data.skill.lower()}", skill=data.skill, **alt)


def _week_task(db: Session, e: Enrollment, week_no: int) -> Task:
    task = next((t for t in _upcoming(db, e) if t.week_no == week_no), None)
    if task is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That week has started or already has a submission")
    return task


@router.put("/mentor/students/{eid}/swaps/{week_no}", response_model=SwapOut)
def save_swap(eid: int, week_no: int, data: SwapIn, user: User = Depends(require_role("mentor", "admin")),
              db: Session = Depends(get_db)):
    e = _enrollment(db, user, eid)
    task = _week_task(db, e, week_no)
    s = db.scalar(select(TaskSwap).where(TaskSwap.enrollment_id == e.id, TaskSwap.task_id == task.id))
    if s is None:
        s = TaskSwap(enrollment_id=e.id, task_id=task.id, title="", brief="")
        db.add(s)
    s.title, s.brief, s.deliverables, s.reason, s.skill, s.approved_by = (
        data.title, data.brief, data.deliverables, data.reason, data.skill, user.id)
    audit(db, user, "task_swap.save", "enrollment", e.id)
    notify(db, e.user_id, "week_unlocked", f"Week {week_no} was tailored for you",
           data.reason or "Your mentor adjusted this week's task.", link=f"/learn/{e.id}#week-{week_no}",
           dedupe_key=f"swap-{e.id}-{task.id}")
    db.commit()
    return SwapOut(week_no=week_no, task_id=task.id, **data.model_dump())


@router.delete("/mentor/students/{eid}/swaps/{week_no}", status_code=status.HTTP_204_NO_CONTENT)
def remove_swap(eid: int, week_no: int, user: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)):
    e = _enrollment(db, user, eid)
    task = _week_task(db, e, week_no)
    s = db.scalar(select(TaskSwap).where(TaskSwap.enrollment_id == e.id, TaskSwap.task_id == task.id))
    if s:
        db.delete(s)
        audit(db, user, "task_swap.remove", "enrollment", e.id)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/skills/{eid}", response_model=list[SkillOut])
def my_skills(eid: int, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    e = db.get(Enrollment, eid)
    if e is None or e.user_id != user.id or e.status not in ("active", "completed"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Enrolment not found")
    return [SkillOut(**s.__dict__) for s in skill_scores(db, e) if s.score is not None]
