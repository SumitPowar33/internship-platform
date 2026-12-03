"""Resources library: study links per track and week (videos, cheat sheets, PDFs, practice).

Students see resources of tracks they have started, up to their current week. Mentors and admins
add, edit and remove links. Each resource's title and description also go into the AI mentor's
knowledge base, so its answers and the library use the same material.
"""

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_role
from app.models import RESOURCE_KINDS, KnowledgeDoc, Resource, ResourceProgress, Track, User
from app.services.access import is_staff, started_enrollment
from app.services.ai import AIProviderError, get_embedder
from app.services.ai.rag import ingest_document
from app.services.audit import audit
from app.services.progress import current_week

router = APIRouter(prefix="/api/resources", tags=["resources"])
KIND_PATTERN = "^(" + "|".join(RESOURCE_KINDS) + ")$"


def _https(v: str) -> str:
    parts = urlsplit(v)
    if parts.scheme != "https" or not parts.hostname or "." not in parts.hostname or parts.username:
        raise ValueError("Use a full https:// link")
    if any(c.isspace() for c in v):
        raise ValueError("Links cannot contain spaces")
    return v


class ResourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    track_slug: str = Field(max_length=80)
    week_no: int | None = Field(default=None, ge=1, le=52)
    kind: str = Field(pattern=KIND_PATTERN)
    title: str = Field(min_length=3, max_length=200)
    url: str = Field(max_length=500)
    description: str = Field(default="", max_length=2000)
    minutes: int | None = Field(default=None, ge=1, le=1000)
    pages: int | None = Field(default=None, ge=1, le=2000)

    _check_url = field_validator("url")(_https)


class ResourceUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    week_no: int | None = Field(default=None, ge=1, le=52)
    kind: str | None = Field(default=None, pattern=KIND_PATTERN)
    title: str | None = Field(default=None, min_length=3, max_length=200)
    url: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=2000)
    minutes: int | None = Field(default=None, ge=1, le=1000)
    pages: int | None = Field(default=None, ge=1, le=2000)

    @field_validator("url")
    @classmethod
    def _url(cls, v):
        return _https(v) if v is not None else v


class ResourceOut(BaseModel):
    id: int
    track_slug: str
    week_no: int | None
    kind: str
    title: str
    url: str
    description: str
    minutes: int | None
    pages: int | None
    done: bool


class ResourceListOut(BaseModel):
    current_week: int | None  # None for staff (they see every week)
    done: int
    total: int
    items: list[ResourceOut]


def _track(db: Session, slug: str) -> Track:
    track = db.scalar(select(Track).where(Track.slug == slug))
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    return track


def _knowledge_text(r: Resource) -> str:
    label = r.kind.replace("_", " ")
    week = f"Week {r.week_no} " if r.week_no else ""
    return f"{week}{label}: {r.title}\n\n{r.description}\n\nLink: {r.url}".strip()


def _sync_knowledge(db: Session, r: Resource, track_id: int) -> None:
    """Keep the AI mentor's copy of this resource in step (best effort: the library works without it)."""
    if r.knowledge_doc_id:
        db.execute(delete(KnowledgeDoc).where(KnowledgeDoc.id == r.knowledge_doc_id))
        r.knowledge_doc_id = None
    if not r.is_active:
        return
    try:
        doc = ingest_document(db, get_embedder(), track_id, f"Resource · {r.title}", _knowledge_text(r), r.url)
        r.knowledge_doc_id = doc.id
    except AIProviderError:
        pass


@router.get("", response_model=ResourceListOut)
def list_resources(
    track_slug: str = Query(max_length=80),
    week: int | None = Query(default=None, ge=1, le=52),
    kind: str | None = Query(default=None, pattern=KIND_PATTERN),
    q: str | None = Query(default=None, max_length=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    track = _track(db, track_slug)
    week_limit = None
    if not is_staff(user):
        started = started_enrollment(db, user, track.id) if track.is_active else None
        if started is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Resources open once your program has started")
        enrollment, program = started
        week_limit = current_week(enrollment, program.total_weeks)

    stmt = select(Resource).where(Resource.track_id == track.id, Resource.is_active.is_(True))
    if week_limit is not None:
        stmt = stmt.where(or_(Resource.week_no.is_(None), Resource.week_no <= week_limit))
    if week is not None:
        stmt = stmt.where(Resource.week_no == week)
    if kind:
        stmt = stmt.where(Resource.kind == kind)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Resource.title).like(like), func.lower(Resource.description).like(like)))
    rows = db.scalars(stmt.order_by(Resource.week_no.desc().nulls_last(), Resource.kind, Resource.id)).all()

    done_ids = set(db.scalars(
        select(ResourceProgress.resource_id)
        .where(ResourceProgress.user_id == user.id, ResourceProgress.resource_id.in_([r.id for r in rows]))
    ))
    items = [
        ResourceOut(id=r.id, track_slug=track.slug, week_no=r.week_no, kind=r.kind, title=r.title, url=r.url,
                    description=r.description, minutes=r.minutes, pages=r.pages, done=r.id in done_ids)
        for r in rows
    ]
    return ResourceListOut(current_week=week_limit, done=len(done_ids), total=len(items), items=items)


def _visible_to(db: Session, user: User, resource_id: int) -> Resource:
    r = db.get(Resource, resource_id)
    if r is None or not r.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    if not is_staff(user):
        started = started_enrollment(db, user, r.track_id)
        if started is None or (r.week_no and r.week_no > current_week(started[0], started[1].total_weeks)):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    return r


@router.put("/{resource_id}/done", status_code=status.HTTP_204_NO_CONTENT)
def mark_done(resource_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = _visible_to(db, user, resource_id)
    exists = db.scalar(select(ResourceProgress.id).where(ResourceProgress.user_id == user.id,
                                                         ResourceProgress.resource_id == r.id))
    if not exists:
        db.add(ResourceProgress(user_id=user.id, resource_id=r.id))
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{resource_id}/done", status_code=status.HTTP_204_NO_CONTENT)
def unmark_done(resource_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = _visible_to(db, user, resource_id)
    db.execute(delete(ResourceProgress).where(ResourceProgress.user_id == user.id, ResourceProgress.resource_id == r.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("", response_model=ResourceOut, status_code=status.HTTP_201_CREATED)
def add_resource(
    data: ResourceIn, staff: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)
):
    track = _track(db, data.track_slug)
    r = Resource(track_id=track.id, added_by=staff.id, **data.model_dump(exclude={"track_slug"}))
    db.add(r)
    db.flush()
    _sync_knowledge(db, r, track.id)
    audit(db, staff, "resource.create", "resource", r.id)
    db.commit()
    return ResourceOut(track_slug=track.slug, done=False,
                       **{k: getattr(r, k) for k in ("id", "week_no", "kind", "title", "url", "description",
                                                     "minutes", "pages")})


@router.patch("/{resource_id}", response_model=ResourceOut)
def edit_resource(
    resource_id: int,
    data: ResourceUpdateIn,
    staff: User = Depends(require_role("mentor", "admin")),
    db: Session = Depends(get_db),
):
    r = _visible_to(db, staff, resource_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(r, key, value)
    _sync_knowledge(db, r, r.track_id)
    audit(db, staff, "resource.update", "resource", r.id)
    db.commit()
    slug = db.scalar(select(Track.slug).where(Track.id == r.track_id))
    return ResourceOut(track_slug=slug, done=False,
                       **{k: getattr(r, k) for k in ("id", "week_no", "kind", "title", "url", "description",
                                                     "minutes", "pages")})


@router.delete("/{resource_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_resource(
    resource_id: int, staff: User = Depends(require_role("mentor", "admin")), db: Session = Depends(get_db)
):
    r = _visible_to(db, staff, resource_id)
    r.is_active = False  # kept for history; students' done marks stay valid
    _sync_knowledge(db, r, r.track_id)
    audit(db, staff, "resource.remove", "resource", r.id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
