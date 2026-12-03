"""Concept Lab: published 3D lessons are public (they double as marketing); drafts are staff-only.

Admins add and edit lessons. Models are glTF files served by the web app under /models/ (or an https URL).
"""

import re

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.models import Concept, Track, User
from app.services.audit import audit

router = APIRouter(prefix="/api", tags=["concept lab"])
_POSITION = re.compile(r"^-?\d+(\.\d+)? -?\d+(\.\d+)? -?\d+(\.\d+)?$")


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=3, max_length=120)
    text: str = Field(min_length=10, max_length=1200)
    position: str | None = Field(default=None, max_length=60)

    @field_validator("position")
    @classmethod
    def _xyz(cls, v):
        if v is not None and not _POSITION.match(v):
            raise ValueError('Position must be three numbers in metres, like "0.1 0.2 0"')
        return v


class ConceptOut(BaseModel):
    slug: str
    track_slug: str
    track_title: str
    week_no: int | None
    title: str
    summary: str
    minutes: int
    model_url: str
    steps: list[Step]
    supports_ar: bool
    supports_vr: bool
    is_published: bool


class ConceptIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    slug: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
    track_slug: str = Field(max_length=80)
    week_no: int | None = Field(default=None, ge=1, le=52)
    title: str = Field(min_length=3, max_length=200)
    summary: str = Field(default="", max_length=1000)
    minutes: int = Field(default=5, ge=1, le=60)
    model_url: str = Field(max_length=300)
    steps: list[Step] = Field(min_length=1, max_length=12)
    supports_ar: bool = True
    supports_vr: bool = False
    is_published: bool = False

    @field_validator("model_url")
    @classmethod
    def _model(cls, v: str) -> str:
        ok_local = re.fullmatch(r"/models/[a-z0-9-]+\.glb", v)
        if not (ok_local or (v.startswith("https://") and v.endswith(".glb"))):
            raise ValueError("Use a .glb file under /models/ or an https:// link to a .glb file")
        return v


class ConceptUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=3, max_length=200)
    summary: str | None = Field(default=None, max_length=1000)
    minutes: int | None = Field(default=None, ge=1, le=60)
    steps: list[Step] | None = Field(default=None, min_length=1, max_length=12)
    supports_ar: bool | None = None
    supports_vr: bool | None = None
    is_published: bool | None = None


def _out(db: Session, c: Concept) -> ConceptOut:
    track = db.get(Track, c.track_id)
    return ConceptOut(
        slug=c.slug, track_slug=track.slug, track_title=track.title, week_no=c.week_no, title=c.title,
        summary=c.summary, minutes=c.minutes, model_url=c.model_url, steps=c.steps, supports_ar=c.supports_ar,
        supports_vr=c.supports_vr, is_published=c.is_published,
    )


@router.get("/concepts", response_model=list[ConceptOut])
def list_concepts(track_slug: str | None = Query(default=None, max_length=80), db: Session = Depends(get_db)):
    stmt = (
        select(Concept).join(Track, Track.id == Concept.track_id)
        .where(Concept.is_published.is_(True), Track.is_active.is_(True))
        .order_by(Track.id, Concept.week_no.nulls_last(), Concept.id)
    )
    if track_slug:
        stmt = stmt.where(Track.slug == track_slug)
    return [_out(db, c) for c in db.scalars(stmt)]


@router.get("/concepts/{slug}", response_model=ConceptOut)
def get_concept(slug: str, db: Session = Depends(get_db)):
    c = db.scalar(select(Concept).where(Concept.slug == slug, Concept.is_published.is_(True)))
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Concept not found")
    return _out(db, c)


@router.get("/admin/concepts", response_model=list[ConceptOut])
def admin_concepts(_: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    return [_out(db, c) for c in db.scalars(select(Concept).order_by(Concept.id))]


@router.post("/admin/concepts", response_model=ConceptOut, status_code=status.HTTP_201_CREATED)
def create_concept(data: ConceptIn, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    track = db.scalar(select(Track).where(Track.slug == data.track_slug))
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    if db.scalar(select(Concept.id).where(Concept.slug == data.slug)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A concept with this slug exists")
    c = Concept(track_id=track.id, **data.model_dump(exclude={"track_slug", "steps"}),
                steps=[s.model_dump() for s in data.steps])
    db.add(c)
    db.flush()
    audit(db, admin, "concept.create", "concept", c.id)
    db.commit()
    return _out(db, c)


@router.patch("/admin/concepts/{slug}", response_model=ConceptOut)
def update_concept(
    slug: str, data: ConceptUpdateIn, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)
):
    c = db.scalar(select(Concept).where(Concept.slug == slug))
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Concept not found")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(c, key, [s for s in value] if key == "steps" else value)
    audit(db, admin, "concept.update", "concept", c.id)
    db.commit()
    return _out(db, c)
