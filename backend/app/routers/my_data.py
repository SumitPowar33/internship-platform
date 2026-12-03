"""Download my data and delete my account (India's DPDP Act: access and erasure).

The export holds the user's own records. It never contains the correct answers of test or quiz
questions, other people's data, or secrets. Deleting needs the password and the word DELETE;
admins cannot delete themselves here (another admin must, so the platform is never locked out).
Audit log rows keep the action but lose the link to the person.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import (
    AIMessage, Certificate, Enrollment, ForumAnswer, ForumQuestion, Notification, Program, QuizAttempt, Rating,
    ResourceProgress, Submission, Task, TestAttempt, Track, User, Viva,
)
from app.security import verify_password
from app.services.audit import audit

router = APIRouter(prefix="/api/me", tags=["my-data"])


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def export_user(db: Session, u: User) -> dict:
    enrollments = []
    for e, p, t in db.execute(select(Enrollment, Program, Track).join(Program, Program.id == Enrollment.program_id)
                              .join(Track, Track.id == Program.track_id).where(Enrollment.user_id == u.id)):
        subs = []
        for s, task in db.execute(select(Submission, Task).join(Task, Task.id == Submission.task_id)
                                  .where(Submission.enrollment_id == e.id).order_by(Submission.id)):
            v = db.scalar(select(Viva).where(Viva.submission_id == s.id))
            subs.append({
                "week": task.week_no, "task": task.title, "url": s.url, "notes": s.notes, "status": s.status,
                "score": s.score, "feedback": s.feedback, "submitted_at": _iso(s.created_at), "reviewed_at": _iso(s.reviewed_at),
                "viva": {"status": v.status, "questions": [q.get("question") for q in v.questions or []], "answers": v.answers,
                         "ai_use": v.ai_use, "ai_use_note": v.ai_use_note, "ai_draft_score": v.ai_score} if v else None,
            })
        cert = db.scalar(select(Certificate).where(Certificate.enrollment_id == e.id))
        enrollments.append({
            "track": t.title, "months": p.months, "status": e.status, "start_date": _iso(e.start_date),
            "submissions": subs, "certificate": {"code": cert.code, "issued_at": _iso(cert.issued_at), "revoked": cert.revoked} if cert else None,
        })
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": {"name": u.name, "email": u.email, "role": u.role, "date_of_birth": _iso(u.dob),
                    "guardian_email": u.guardian_email, "guardian_consent": u.guardian_consent, "created_at": _iso(u.created_at),
                    "portfolio": {"public": u.portfolio_public, "handle": u.portfolio_handle, "headline": u.portfolio_headline,
                                  "ask_enabled": u.portfolio_chat}},
        "enrollments": enrollments,
        # only the level and score: the questions' correct answers are never shared
        "skill_tests": [{"level": a.level, "score": a.score, "submitted_at": _iso(a.submitted_at)}
                        for a in db.scalars(select(TestAttempt).where(TestAttempt.user_id == u.id))],
        "quiz_attempts": [{"quiz_id": a.quiz_id, "my_answers": a.answers, "score": a.score, "time_taken_ms": a.time_taken_ms,
                           "played_at": _iso(a.created_at)} for a in db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == u.id))],
        "ai_mentor_messages": [{"role": m.role, "content": m.content, "at": _iso(m.created_at)}
                               for m in db.scalars(select(AIMessage).where(AIMessage.user_id == u.id).order_by(AIMessage.id))],
        "forum_questions": [{"title": q.title, "body": q.body, "at": _iso(q.created_at)}
                            for q in db.scalars(select(ForumQuestion).where(ForumQuestion.user_id == u.id))],
        "forum_answers": [{"question_id": a.question_id, "body": a.body, "at": _iso(a.created_at)}
                          for a in db.scalars(select(ForumAnswer).where(ForumAnswer.user_id == u.id))],
        "ratings": [{"kind": r.kind, "item_id": r.target_id, "stars": r.stars, "comment": r.comment}
                    for r in db.scalars(select(Rating).where(Rating.user_id == u.id))],
        "resources_done": [r.resource_id for r in db.scalars(select(ResourceProgress).where(ResourceProgress.user_id == u.id))],
        "notifications": [{"title": n.title, "body": n.body, "at": _iso(n.created_at), "read": n.is_read}
                          for n in db.scalars(select(Notification).where(Notification.user_id == u.id).order_by(Notification.id))],
    }


@router.get("/export")
def download_my_data(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return JSONResponse(export_user(db, user), headers={
        "Content-Disposition": f'attachment; filename="internforge-my-data-{datetime.now(timezone.utc):%Y%m%d}.json"',
        "Cache-Control": "no-store",
    })


class DeleteIn(BaseModel):
    password: str
    confirm: str


@router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(data: DeleteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if data.confirm != "DELETE":
        raise HTTPException(422, 'Type DELETE to confirm')
    if not verify_password(user.password_hash, data.password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Wrong password")
    if user.role == "admin":
        raise HTTPException(status.HTTP_409_CONFLICT, "Admins are removed by another admin, so the platform is never locked out")
    audit(db, user, "account.delete", "user", user.id)
    db.flush()
    db.delete(user)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
