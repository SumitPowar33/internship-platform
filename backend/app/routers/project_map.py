"""'Your own project in 3D': the architecture of a submitted GitHub repo as layers and links.

Built from the repository's file list only (no file contents, no AI), cached per submission.
The student who submitted it, their assigned mentor and admins can see it.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import ProjectMap, Task, User
from app.routers.viva import _load
from app.services.architecture import build_model
from app.services.repo import RepoError, fetch_repo_tree, parse_github_url

router = APIRouter(prefix="/api/submissions", tags=["project-map"])
REBUILD_AFTER = timedelta(minutes=10)


class LayerOut(BaseModel):
    key: str
    title: str
    what: str
    count: int
    files: list[str]



class MapOut(BaseModel):
    submission_id: int
    task_title: str
    repo: str
    commit_sha: str
    files: int
    stack: list[str]
    layers: list[LayerOut]
    links: list[dict]
    built_at: datetime


def _out(db: Session, m: ProjectMap) -> MapOut:
    from app.models import Submission

    sub = db.get(Submission, m.submission_id)
    task = db.get(Task, sub.task_id)
    return MapOut(submission_id=m.submission_id, task_title=task.title, repo=m.repo, commit_sha=m.commit_sha,
                  files=m.model.get("files", 0), stack=m.model.get("stack", []), layers=m.model.get("layers", []),
                  links=m.model.get("links", []), built_at=m.created_at)


@router.get("/{submission_id}/architecture", response_model=MapOut)
def get_map(submission_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _load(db, submission_id, user)
    m = db.scalar(select(ProjectMap).where(ProjectMap.submission_id == submission_id))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No map yet")
    return _out(db, m)


@router.post("/{submission_id}/architecture", response_model=MapOut)
def build_map(submission_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub, e, staff = _load(db, submission_id, user)
    if not staff and e.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found")
    m = db.scalar(select(ProjectMap).where(ProjectMap.submission_id == sub.id))
    if m is not None and datetime.now(timezone.utc) - m.created_at < REBUILD_AFTER:
        return _out(db, m)
    ref = parse_github_url(sub.url)
    if ref is None:
        raise HTTPException(422, "The 3D map needs a public GitHub repository link")
    try:
        sha, paths = fetch_repo_tree(ref)
    except RepoError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT if not exc.retry else status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    model = build_model(paths)
    if not model["layers"]:
        raise HTTPException(422, "We could not find code files in this repository")
    if m is None:
        m = ProjectMap(submission_id=sub.id, repo=ref.full_name, commit_sha=sha, model=model)
        db.add(m)
    else:
        m.repo, m.commit_sha, m.model, m.created_at = ref.full_name, sha, model, datetime.now(timezone.utc)
    db.commit()
    db.refresh(m)
    return _out(db, m)
