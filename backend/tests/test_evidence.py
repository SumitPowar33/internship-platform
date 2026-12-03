import base64
import hashlib
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import select

from app.config import Settings, get_settings
from app.models import Certificate, Enrollment, Submission, Task, Viva
from app.services import evidence as ev
from tests.test_certificates import claim, complete, world  # noqa: F401  (fixture)

SHA = "b" * 40


def add_work(db, w):
    e = db.get(Enrollment, w["eid"])
    tasks = list(db.scalars(select(Task).where(Task.program_id == e.program_id).order_by(Task.week_no)).all())[:2]
    now = datetime.now(timezone.utc)
    first = Submission(enrollment_id=e.id, task_id=tasks[0].id, url="https://github.com/s/w1", status="changes_requested")
    db.add(first)
    db.flush()
    w1 = Submission(enrollment_id=e.id, task_id=tasks[0].id, url="https://github.com/s/w1", status="approved",
                    score=8, reviewed_at=now, commit_sha=SHA)
    w2 = Submission(enrollment_id=e.id, task_id=tasks[1].id, url="https://s.netlify.app", status="approved",
                    score=9, reviewed_at=now)
    db.add_all([w1, w2])
    db.flush()
    db.add(Viva(submission_id=w1.id, status="answered", repo="s/w1", commit_sha=SHA, questions=[], answers=["x"],
                ai_use="some", ai_score=4, ai_feedback="hint"))
    db.flush()
    return tasks


def test_claim_freezes_and_signs_evidence(client, auth_header, world, db):  # noqa: F811
    tasks = add_work(db, world)
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    body = client.get(f"/api/public/verify/{code}").json()
    assert body["signature_valid"] is True
    weeks = body["evidence"]["weeks"]
    assert [w["week"] for w in weeks] == [1, 2]
    assert weeks[0] == {**weeks[0], "task": tasks[0].title, "commit": SHA, "mentor_score": 8,
                        "first_attempt": False, "viva": "answered", "ai_use": "some"}
    assert weeks[1]["viva"] is None and weeks[1]["first_attempt"] is True
    assert "ai_score" not in str(body["evidence"]) and "hint" not in str(body["evidence"])  # AI hint is not evidence
    assert world["student"].email not in str(body)


def test_anyone_can_check_the_signature_with_the_public_key(client, auth_header, world, db):  # noqa: F811
    add_work(db, world)
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    body = client.get(f"/api/public/verify/{code}").json()
    key = client.get("/api/public/evidence-key").json()
    assert key["algorithm"] == "Ed25519" and key["key_id"] == body["signing_key_id"]
    raw = ev.canonical(body["evidence"])
    assert hashlib.sha256(raw).hexdigest() == body["evidence_sha256"]
    Ed25519PublicKey.from_public_bytes(base64.b64decode(key["public_key"])).verify(base64.b64decode(body["signature"]), raw)


def test_tampering_shows_on_verify(client, auth_header, world, db):  # noqa: F811
    add_work(db, world)
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    cert = db.scalar(select(Certificate).where(Certificate.code == code))
    cert.evidence = {**cert.evidence, "weeks": [{**cert.evidence["weeks"][0], "mentor_score": 10}]}
    db.flush()
    assert client.get(f"/api/public/verify/{code}").json()["signature_valid"] is False


def test_claim_again_keeps_the_same_seal(client, auth_header, world, db):  # noqa: F811
    add_work(db, world)
    complete(db, world)
    claim(client, auth_header, world["student"], world["eid"])
    cert = db.scalar(select(Certificate).where(Certificate.enrollment_id == world["eid"]))
    sig = cert.signature
    claim(client, auth_header, world["student"], world["eid"])
    db.refresh(cert)
    assert cert.signature == sig


def test_revoked_and_old_certificates_show_no_evidence(client, auth_header, world, db):  # noqa: F811
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    cert = db.scalar(select(Certificate).where(Certificate.code == code))
    cert.evidence = None
    db.flush()
    assert client.get(f"/api/public/verify/{code}").json()["signature_valid"] is None
    cert.revoked = True
    db.flush()
    assert client.get(f"/api/public/verify/{code}").json()["evidence"] is None


def test_check_rejects_wrong_key_id_and_bad_signature():
    data = {"a": 1}
    digest, sig, kid = ev.sign(data)
    assert ev.check(data, digest, sig, kid)
    assert not ev.check(data, digest, sig, "0" * 16)
    assert not ev.check(data, digest, base64.b64encode(b"x" * 64).decode(), kid)
    assert not ev.check({"a": 2}, digest, sig, kid)


def test_configured_key_is_used_and_validated(monkeypatch):
    seed = bytes(range(32))
    monkeypatch.setenv("EVIDENCE_SIGNING_KEY", base64.b64encode(seed).decode())
    get_settings.cache_clear()
    ev.signing_key.cache_clear()
    try:
        assert ev.signing_key().key_id == ev.signing_key().key_id
        monkeypatch.setenv("EVIDENCE_SIGNING_KEY", base64.b64encode(b"short").decode())
        get_settings.cache_clear()
        ev.signing_key.cache_clear()
        with pytest.raises(ValueError, match="32 bytes"):
            ev.signing_key()
    finally:
        monkeypatch.delenv("EVIDENCE_SIGNING_KEY")
        get_settings.cache_clear()
        ev.signing_key.cache_clear()


def test_staging_requires_a_signing_key():
    with pytest.raises(ValueError, match="EVIDENCE_SIGNING_KEY"):
        Settings(env="staging", jwt_secret="x" * 40, evidence_signing_key="")
    assert Settings(env="staging", jwt_secret="x" * 40, evidence_signing_key="abc").env == "staging"
