import re
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app.models import AuditLog, Enrollment, Program, Track
from app.seed import run_seed
from app.services.certificates import DISCLAIMER, PROGRAM_WORDING, CertificateInfo, new_code, render_pdf


@pytest.fixture
def world(db, client, make_user, auth_header):
    run_seed(db, env="production")
    student, other, admin = make_user("s@x.com"), make_user("o@x.com"), make_user("a@x.com", "admin")
    track = db.scalar(select(Track).where(Track.slug == "python"))
    program = db.scalar(select(Program).where(Program.track_id == track.id, Program.months == 3))
    eid = client.post("/api/enrollments", headers=auth_header(student), json={"program_id": program.id}).json()[
        "enrollment"]["id"]
    client.post(f"/api/admin/enrollments/{eid}/activate", headers=auth_header(admin),
                json={"start_date": "2026-09-01"})
    return {"student": student, "other": other, "admin": admin, "eid": eid}


def complete(db, world):
    db.get(Enrollment, world["eid"]).status = "completed"
    db.flush()


def claim(client, auth_header, who, eid):
    return client.post(f"/api/certificates/claim/{eid}", headers=auth_header(who))


# ---------- service ----------

def test_codes_are_unique_readable_and_prefixed():
    codes = {new_code("python") for _ in range(500)}
    assert len(codes) == 500
    assert all(re.fullmatch(r"IF-PY-[A-HJ-NP-Z2-9]{8}", c) for c in codes)
    assert new_code("unknown").startswith("IF-GEN-")


def test_pdf_has_required_wording_and_no_false_claims():
    pdf = render_pdf(CertificateInfo("IF-PY-ABCDEFGH", "Priya Deshmukh", "Python Development", 3,
                                     date(2026, 9, 1), date(2026, 12, 1)))
    assert pdf.startswith(b"%PDF")
    text = pdf.decode("latin-1")
    for expected in ("Priya Deshmukh", PROGRAM_WORDING, "IF-PY-ABCDEFGH", "/verify/IF-PY-ABCDEFGH", "not a job offer"):
        assert expected in text, expected
    assert "AICTE" not in text and "guarantee" not in text.lower()


# ---------- claim ----------

def test_cannot_claim_before_completion(client, auth_header, world):
    r = claim(client, auth_header, world["student"], world["eid"])
    assert r.status_code == 409


def test_claim_after_completion(client, auth_header, world, db):
    complete(db, world)
    r = claim(client, auth_header, world["student"], world["eid"])
    assert r.status_code == 200
    body = r.json()
    assert body["program"] == PROGRAM_WORDING and body["months"] == 3 and not body["revoked"]
    assert body["start_date"] == "2026-09-01"
    assert body["verify_url"].endswith(f"/verify/{body['code']}")


def test_claim_is_idempotent(client, auth_header, world, db):
    complete(db, world)
    first = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    assert claim(client, auth_header, world["student"], world["eid"]).json()["code"] == first


def test_cannot_claim_someone_elses(client, auth_header, world, db):
    complete(db, world)
    assert claim(client, auth_header, world["other"], world["eid"]).status_code == 404
    assert claim(client, auth_header, world["student"], 999999).status_code == 404


def test_linkedin_link(client, auth_header, world, db):
    complete(db, world)
    body = claim(client, auth_header, world["student"], world["eid"]).json()
    parts = urlsplit(body["linkedin_url"])
    q = parse_qs(parts.query)
    assert parts.netloc == "www.linkedin.com" and q["certId"] == [body["code"]]
    assert q["organizationName"] == ["InternForge"] and PROGRAM_WORDING in q["name"][0]


def test_my_certificates_only_mine(client, auth_header, world, db):
    complete(db, world)
    claim(client, auth_header, world["student"], world["eid"])
    assert len(client.get("/api/certificates/me", headers=auth_header(world["student"])).json()) == 1
    assert client.get("/api/certificates/me", headers=auth_header(world["other"])).json() == []


# ---------- pdf ----------

def test_owner_and_admin_can_download_pdf(client, auth_header, world, db):
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    for who in (world["student"], world["admin"]):
        r = client.get(f"/api/certificates/{code}/pdf", headers=auth_header(who))
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
        assert r.content.startswith(b"%PDF") and code in r.headers["content-disposition"]


def test_others_cannot_download_pdf(client, auth_header, world, db):
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    assert client.get(f"/api/certificates/{code}/pdf", headers=auth_header(world["other"])).status_code == 404
    assert client.get(f"/api/certificates/{code}/pdf").status_code == 401
    assert client.get("/api/certificates/IF-PY-NOPE0000/pdf", headers=auth_header(world["admin"])).status_code == 404


# ---------- public verify ----------

def test_public_verify_valid(client, auth_header, world, db):
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    r = client.get(f"/api/public/verify/{code.lower()}")
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] and body["status"] == "valid" and body["student_name"] == world["student"].name
    assert body["program"] == PROGRAM_WORDING and body["note"] == DISCLAIMER
    assert "email" not in r.text and world["student"].email not in r.text


def test_public_verify_unknown(client, world):
    assert client.get("/api/public/verify/IF-PY-ZZZZZZZZ").status_code == 404


# ---------- revoke ----------

def test_admin_revokes(client, auth_header, world, db):
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    r = client.post(f"/api/admin/certificates/{code}/revoke", headers=auth_header(world["admin"]),
                    json={"reason": "Plagiarised capstone"})
    assert r.status_code == 200 and r.json()["revoked"]
    v = client.get(f"/api/public/verify/{code}").json()
    assert v["valid"] is False and v["status"] == "revoked"
    assert client.get(f"/api/certificates/{code}/pdf", headers=auth_header(world["student"])).status_code == 410
    assert db.scalar(select(AuditLog).where(AuditLog.action == "certificate.revoke"))
    again = client.post(f"/api/admin/certificates/{code}/revoke", headers=auth_header(world["admin"]),
                        json={"reason": "again please"})
    assert again.status_code == 409


def test_revoke_rules(client, auth_header, world, db):
    complete(db, world)
    code = claim(client, auth_header, world["student"], world["eid"]).json()["code"]
    url = f"/api/admin/certificates/{code}/revoke"
    assert client.post(url, headers=auth_header(world["student"]), json={"reason": "because"}).status_code == 403
    assert client.post(url, headers=auth_header(world["admin"]), json={"reason": "no"}).status_code == 422
    assert client.post("/api/admin/certificates/IF-PY-ZZZZZZZZ/revoke", headers=auth_header(world["admin"]),
                       json={"reason": "missing cert"}).status_code == 404
