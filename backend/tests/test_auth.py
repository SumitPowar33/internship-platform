from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings
from app.deps import require_role
from app.models import User
from app.ratelimit import LoginLimiter
from app.security import create_access_token, decode_access_token, hash_password, verify_password


def years_ago(years: int, extra_days: int = 0) -> str:
    today = date.today()
    try:
        d = today.replace(year=today.year - years)
    except ValueError:  # 29 Feb
        d = today.replace(year=today.year - years, day=28)
    return (d + timedelta(days=extra_days)).isoformat()


def adult(**over):
    data = {"name": "Priya Deshmukh", "email": "Priya@Example.com", "password": "Passw0rd", "dob": years_ago(20)}
    data.update(over)
    return data


# ---------- registration ----------

def test_register_adult(client, db):
    r = client.post("/api/auth/register", json=adult())
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "priya@example.com" and body["role"] == "student"
    assert "password" not in str(body) and "password_hash" not in body
    user = db.get(User, body["id"])
    assert user.password_hash != "Passw0rd" and verify_password(user.password_hash, "Passw0rd")


def test_register_adult_drops_guardian_details(client, db):
    r = client.post("/api/auth/register", json=adult(guardian_email="mum@example.com", guardian_consent=True))
    user = db.get(User, r.json()["id"])
    assert user.guardian_email is None and user.guardian_consent is False


def test_register_cannot_choose_role(client):
    r = client.post("/api/auth/register", json=adult(role="admin"))
    assert r.status_code == 422


def test_register_duplicate_email(client):
    assert client.post("/api/auth/register", json=adult()).status_code == 201
    r = client.post("/api/auth/register", json=adult(email="priya@example.com"))
    assert r.status_code == 409


@pytest.mark.parametrize("password", ["short1", "onlyletters", "12345678"])
def test_register_weak_password(client, password):
    assert client.post("/api/auth/register", json=adult(password=password)).status_code == 422


def test_register_under_13_rejected(client):
    r = client.post("/api/auth/register", json=adult(dob=years_ago(12)))
    assert r.status_code == 422 and "at least 13" in r.text


def test_register_turns_13_today_allowed_with_guardian(client):
    r = client.post(
        "/api/auth/register",
        json=adult(dob=years_ago(13), guardian_email="dad@example.com", guardian_consent=True),
    )
    assert r.status_code == 201


def test_register_minor_needs_guardian_consent(client):
    assert client.post("/api/auth/register", json=adult(dob=years_ago(16))).status_code == 422
    r = client.post("/api/auth/register", json=adult(dob=years_ago(16), guardian_email="dad@example.com"))
    assert r.status_code == 422


def test_register_minor_guardian_email_must_differ(client):
    r = client.post(
        "/api/auth/register",
        json=adult(dob=years_ago(16), guardian_email="priya@example.com", guardian_consent=True),
    )
    assert r.status_code == 422


def test_register_minor_with_guardian_kept(client, db):
    r = client.post(
        "/api/auth/register",
        json=adult(dob=years_ago(16), guardian_email="Dad@Example.com", guardian_consent=True),
    )
    assert r.status_code == 201
    user = db.get(User, r.json()["id"])
    assert user.guardian_email == "dad@example.com" and user.guardian_consent


def test_register_future_dob(client):
    future = (date.today() + timedelta(days=1)).isoformat()
    assert client.post("/api/auth/register", json=adult(dob=future)).status_code == 422


def test_register_rejects_unknown_fields(client):
    assert client.post("/api/auth/register", json=adult(is_active=False)).status_code == 422


# ---------- login ----------

def test_login_and_me(client, make_user):
    make_user("asha@example.com", password="Passw0rd!")
    r = client.post("/api/auth/login", json={"email": "ASHA@example.com", "password": "Passw0rd!"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["email"] == "asha@example.com"


def test_login_wrong_password_and_unknown_email_look_the_same(client, make_user):
    make_user("asha@example.com")
    wrong = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "nope"})
    unknown = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_disabled_account(client, make_user):
    make_user("off@example.com", is_active=False)
    r = client.post("/api/auth/login", json={"email": "off@example.com", "password": "Passw0rd!"})
    assert r.status_code == 401


def test_login_rate_limit_blocks_after_5_failures_even_with_right_password(client, make_user):
    make_user("asha@example.com")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "asha@example.com", "password": "x"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "Passw0rd!"})
    assert r.status_code == 429


def test_login_rate_limit_is_per_email(client, make_user):
    make_user("asha@example.com")
    make_user("ravi@example.com")
    for _ in range(5):
        client.post("/api/auth/login", json={"email": "asha@example.com", "password": "x"})
    r = client.post("/api/auth/login", json={"email": "ravi@example.com", "password": "Passw0rd!"})
    assert r.status_code == 200


def test_successful_login_resets_failures(client, make_user):
    make_user("asha@example.com")
    for _ in range(4):
        client.post("/api/auth/login", json={"email": "asha@example.com", "password": "x"})
    assert client.post("/api/auth/login", json={"email": "asha@example.com", "password": "Passw0rd!"}).status_code == 200
    for _ in range(4):
        client.post("/api/auth/login", json={"email": "asha@example.com", "password": "x"})
    assert client.post("/api/auth/login", json={"email": "asha@example.com", "password": "Passw0rd!"}).status_code == 200


def test_limiter_window_expires():
    now = [1000.0]
    limiter = LoginLimiter(max_failures=2, window=60, clock=lambda: now[0])
    limiter.record_failure("1.1.1.1", "a@x.com")
    limiter.record_failure("1.1.1.1", "a@x.com")
    assert limiter.is_blocked("1.1.1.1", "a@x.com")
    now[0] += 61
    assert not limiter.is_blocked("1.1.1.1", "a@x.com")


# ---------- tokens and /me ----------

def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("header", ["Bearer not-a-token", "Basic abc", "Bearer "])
def test_me_rejects_bad_tokens(client, header):
    assert client.get("/api/auth/me", headers={"Authorization": header}).status_code == 401


def test_expired_token_rejected(client, make_user):
    user = make_user()
    old = datetime.now(timezone.utc) - timedelta(minutes=get_settings().jwt_expire_minutes + 1)
    token = create_access_token(user.id, user.role, now=old)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_other_secret_rejected(client, make_user):
    user = make_user()
    now = datetime.now(timezone.utc)
    forged = jwt.encode(
        {"sub": str(user.id), "role": "admin", "iat": now, "exp": now + timedelta(minutes=5)},
        "attacker-secret",
        algorithm="HS256",
    )
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_unsigned_token_rejected():
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": "1", "iat": now, "exp": now + timedelta(minutes=5)}, None, algorithm="none")
    assert decode_access_token(token) is None


def test_token_with_bad_subject_rejected():
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": "abc", "iat": now, "exp": now + timedelta(minutes=5)}, get_settings().jwt_secret, algorithm="HS256"
    )
    assert decode_access_token(token) is None


def test_token_for_deleted_or_disabled_user_rejected(client, make_user, auth_header, db):
    user = make_user()
    header = auth_header(user)
    user.is_active = False
    db.flush()
    assert client.get("/api/auth/me", headers=header).status_code == 401


def test_bad_stored_hash_never_verifies():
    assert verify_password("not-a-hash", "anything") is False
    assert verify_password(hash_password("Passw0rd"), "wrong") is False


# ---------- roles ----------

def _role_app(db):
    from app.db import get_db

    app = FastAPI()

    @app.get("/admin-only")
    def admin_only(user=Depends(require_role("admin"))):
        return {"ok": user.id}

    @app.get("/staff")
    def staff(user=Depends(require_role("mentor", "admin"))):
        return {"ok": user.id}

    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_require_role_allows_and_denies(db, make_user, auth_header):
    c = _role_app(db)
    student, mentor, admin = make_user("s@x.com"), make_user("m@x.com", "mentor"), make_user("a@x.com", "admin")
    assert c.get("/admin-only", headers=auth_header(student)).status_code == 403
    assert c.get("/admin-only", headers=auth_header(mentor)).status_code == 403
    assert c.get("/admin-only", headers=auth_header(admin)).status_code == 200
    assert c.get("/staff", headers=auth_header(student)).status_code == 403
    assert c.get("/staff", headers=auth_header(mentor)).status_code == 200
    assert c.get("/staff").status_code == 401


def test_role_comes_from_database_not_token(db, make_user):
    """A token claiming 'admin' for a student account must not grant admin access."""
    c = _role_app(db)
    student = make_user("s@x.com")
    token = create_access_token(student.id, "admin")
    assert c.get("/admin-only", headers={"Authorization": f"Bearer {token}"}).status_code == 403


# ---------- headers ----------

def test_api_responses_have_csp(client):
    r = client.get("/api/health")
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]
    assert "Strict-Transport-Security" not in r.headers  # only outside dev


def test_docs_page_works_without_strict_csp(client):
    r = client.get("/docs")
    assert r.status_code == 200 and "Content-Security-Policy" not in r.headers


def test_cors_allows_only_configured_origin(client):
    ok = client.options(
        "/api/health", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}
    )
    bad = client.options(
        "/api/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers


def test_hsts_header_outside_dev(client, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main.settings, "env", "production")
    assert "max-age=" in client.get("/api/health").headers["Strict-Transport-Security"]
