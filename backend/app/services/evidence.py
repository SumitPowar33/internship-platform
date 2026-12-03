"""Signed evidence behind each certificate.

At claim time we freeze what the student actually did, week by week: the task, the link and
commit that was reviewed, the mentor's score and review date, and (if taken) the viva and the
student's own AI-use statement. The record is turned into canonical JSON, hashed with SHA-256
and signed with Ed25519. Anyone can check the signature with the public key from
`GET /api/public/evidence-key`, so a certificate cannot be edited later without it showing.

The AI draft score of the viva is not part of the evidence: it is only a hint for mentors.
"""

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Enrollment, Program, Submission, Task, Track, User, Viva

EVIDENCE_VERSION = 1


@dataclass(frozen=True)
class SigningKey:
    private: Ed25519PrivateKey
    public_b64: str
    key_id: str


def _seed() -> bytes:
    s = get_settings()
    if s.evidence_signing_key:
        seed = base64.b64decode(s.evidence_signing_key, validate=True)
        if len(seed) != 32:
            raise ValueError("EVIDENCE_SIGNING_KEY must be base64 of exactly 32 bytes")
        return seed
    # dev/test only (config refuses to start staging/production without a real key)
    return hashlib.sha256(b"internforge-evidence-dev:" + s.jwt_secret.encode()).digest()


@lru_cache
def signing_key() -> SigningKey:
    private = Ed25519PrivateKey.from_private_bytes(_seed())
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return SigningKey(private, base64.b64encode(raw).decode(), hashlib.sha256(raw).hexdigest()[:16])


def canonical(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def collect(db: Session, enrollment: Enrollment, code: str, issued_at: datetime) -> dict:
    program = db.get(Program, enrollment.program_id)
    track = db.get(Track, program.track_id)
    student = db.get(User, enrollment.user_id)
    weeks = []
    tasks = db.scalars(select(Task).where(Task.program_id == program.id).order_by(Task.week_no))
    for task in tasks:
        sub = db.scalar(
            select(Submission)
            .where(Submission.enrollment_id == enrollment.id, Submission.task_id == task.id, Submission.status == "approved")
            .order_by(Submission.id.desc())
        )
        if sub is None:
            continue
        attempts = db.scalar(
            select(Submission.id).where(Submission.enrollment_id == enrollment.id, Submission.task_id == task.id)
            .order_by(Submission.id).limit(1)
        )
        viva = db.scalar(select(Viva).where(Viva.submission_id == sub.id))
        weeks.append({
            "week": task.week_no,
            "task": task.title,
            "url": sub.url,
            "commit": sub.commit_sha,
            "mentor_score": sub.score,
            "reviewed_on": _iso(sub.reviewed_at),
            "first_attempt": attempts == sub.id,
            "viva": ("code" if viva.commit_sha else "project") if viva and viva.status == "answered" else None,
            "ai_use": viva.ai_use if viva and viva.status == "answered" else None,
        })
    return {
        "v": EVIDENCE_VERSION,
        "certificate": code,
        "student": student.name,
        "track": track.title,
        "months": program.months,
        "start_date": enrollment.start_date.isoformat() if enrollment.start_date else None,
        "issued_at": _iso(issued_at),
        "weeks": weeks,
    }


def sign(evidence: dict) -> tuple[str, str, str]:
    """Return (sha256 hex, base64 signature, key id)."""
    body = canonical(evidence)
    key = signing_key()
    return hashlib.sha256(body).hexdigest(), base64.b64encode(key.private.sign(body)).decode(), key.key_id


def check(evidence: dict, sha256_hex: str, signature_b64: str, key_id: str) -> bool:
    key = signing_key()
    body = canonical(evidence)
    if key_id != key.key_id or hashlib.sha256(body).hexdigest() != sha256_hex:
        return False
    public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key.public_b64))
    try:
        public.verify(base64.b64decode(signature_b64), body)
    except (InvalidSignature, ValueError):
        return False
    return True
