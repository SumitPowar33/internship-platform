from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_role
from app.models import Certificate, Enrollment, Program, Track, User
from app.services import evidence as ev
from app.services.audit import audit
from app.services.certificates import (
    DISCLAIMER,
    PROGRAM_WORDING,
    CertificateInfo,
    linkedin_add_url,
    new_code,
    render_pdf,
    verify_url,
)

router = APIRouter(prefix="/api", tags=["certificates"])


class CertificateOut(BaseModel):
    code: str
    student_name: str
    track_title: str
    months: int
    program: str
    start_date: date | None
    issued_on: date
    revoked: bool
    verify_url: str
    pdf_url: str
    linkedin_url: str


class VerifyOut(BaseModel):
    valid: bool
    code: str
    student_name: str | None = None
    track_title: str | None = None
    months: int | None = None
    program: str | None = None
    issued_on: date | None = None
    status: str
    note: str = DISCLAIMER
    evidence: dict | None = None
    evidence_sha256: str | None = None
    signature: str | None = None
    signing_key_id: str | None = None
    signature_valid: bool | None = None


class EvidenceKeyOut(BaseModel):
    algorithm: str = "Ed25519"
    key_id: str
    public_key: str
    how_to_check: str = (
        "Serialise `evidence` as JSON with sorted keys, no spaces and UTF-8; its SHA-256 must equal "
        "`evidence_sha256`, and `signature` (base64) must verify against `public_key` (base64, raw 32 bytes)."
    )


def _info(db: Session, cert: Certificate) -> tuple[CertificateInfo, Enrollment]:
    e = db.get(Enrollment, cert.enrollment_id)
    program = db.get(Program, e.program_id)
    track = db.get(Track, program.track_id)
    student = db.get(User, e.user_id)
    return (
        CertificateInfo(
            code=cert.code, student_name=student.name, track_title=track.title, months=program.months,
            start_date=e.start_date, issued_on=cert.issued_at.date(),
        ),
        e,
    )


def _out(db: Session, cert: Certificate) -> CertificateOut:
    info, _ = _info(db, cert)
    return CertificateOut(
        code=cert.code,
        student_name=info.student_name,
        track_title=info.track_title,
        months=info.months,
        program=PROGRAM_WORDING,
        start_date=info.start_date,
        issued_on=info.issued_on,
        revoked=cert.revoked,
        verify_url=verify_url(cert.code),
        pdf_url=f"/api/certificates/{cert.code}/pdf",
        linkedin_url=linkedin_add_url(cert.code, info.track_title, info.issued_on),
    )


@router.post("/certificates/claim/{enrollment_id}", response_model=CertificateOut)
def claim(enrollment_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    e = db.get(Enrollment, enrollment_id)
    if e is None or e.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Enrolment not found")
    existing = db.scalar(select(Certificate).where(Certificate.enrollment_id == e.id))
    if existing:
        return _out(db, existing)
    if e.status != "completed":
        raise HTTPException(status.HTTP_409_CONFLICT, "Finish and get every weekly task approved to earn your certificate")
    slug = db.scalar(select(Track.slug).join(Program, Program.track_id == Track.id).where(Program.id == e.program_id))
    for _ in range(5):  # a clash of 8 random characters is very unlikely; retry just in case
        cert = Certificate(code=new_code(slug), enrollment_id=e.id)
        db.add(cert)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            existing = db.scalar(select(Certificate).where(Certificate.enrollment_id == e.id))
            if existing:  # claimed twice at the same moment
                return _out(db, existing)
    else:  # pragma: no cover - practically unreachable
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Please try again")
    db.refresh(cert)
    _seal(db, cert, e)
    return _out(db, cert)


def _seal(db: Session, cert: Certificate, e: Enrollment) -> None:
    """Freeze and sign the evidence of what the student did."""
    cert.evidence = ev.collect(db, e, cert.code, cert.issued_at)
    cert.evidence_sha256, cert.signature, cert.signing_key_id = ev.sign(cert.evidence)
    db.commit()


@router.get("/certificates/me", response_model=list[CertificateOut])
def my_certificates(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    certs = db.scalars(
        select(Certificate).join(Enrollment, Enrollment.id == Certificate.enrollment_id)
        .where(Enrollment.user_id == user.id).order_by(Certificate.id.desc())
    )
    return [_out(db, c) for c in certs]


@router.get("/certificates/{code}/pdf")
def certificate_pdf(code: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cert = db.scalar(select(Certificate).where(Certificate.code == code))
    info, e = _info(db, cert) if cert else (None, None)
    if cert is None or (user.role != "admin" and e.user_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Certificate not found")
    if cert.revoked:
        raise HTTPException(status.HTTP_410_GONE, "This certificate has been revoked")
    return Response(
        content=render_pdf(info),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="InternForge-{cert.code}.pdf"'},
    )


@router.get("/public/verify/{code}", response_model=VerifyOut)
def verify(code: str, db: Session = Depends(get_db)):
    cert = db.scalar(select(Certificate).where(Certificate.code == code.strip().upper()))
    if cert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No certificate has this ID")
    info, _ = _info(db, cert)
    return VerifyOut(
        valid=not cert.revoked,
        code=cert.code,
        student_name=info.student_name,
        track_title=info.track_title,
        months=info.months,
        program=PROGRAM_WORDING,
        issued_on=info.issued_on,
        status="revoked" if cert.revoked else "valid",
        **_evidence_fields(cert),
    )


def _evidence_fields(cert: Certificate) -> dict:
    if cert.revoked or cert.evidence is None:  # older certificates have no evidence
        return {}
    return {
        "evidence": cert.evidence,
        "evidence_sha256": cert.evidence_sha256,
        "signature": cert.signature,
        "signing_key_id": cert.signing_key_id,
        "signature_valid": ev.check(cert.evidence, cert.evidence_sha256, cert.signature, cert.signing_key_id),
    }


@router.get("/public/evidence-key", response_model=EvidenceKeyOut)
def evidence_key():
    key = ev.signing_key()
    return EvidenceKeyOut(key_id=key.key_id, public_key=key.public_b64)


class RevokeIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=5, max_length=500)


@router.post("/admin/certificates/{code}/revoke", response_model=CertificateOut)
def revoke(code: str, data: RevokeIn, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    cert = db.scalar(select(Certificate).where(Certificate.code == code))
    if cert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Certificate not found")
    if cert.revoked:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already revoked")
    cert.revoked = True
    audit(db, admin, "certificate.revoke", "certificate", cert.id)
    db.commit()
    return _out(db, cert)
