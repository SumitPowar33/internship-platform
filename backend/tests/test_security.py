"""Security checks across the whole API (docs/02 section 5)."""

import re

import pytest

from app.main import app

# Endpoints anyone may call without signing in. Everything else must answer 401 to anonymous callers.
PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/tracks"),
    ("GET", "/api/tracks/{slug}"),
    ("GET", "/api/quizzes"),
    ("GET", "/api/quizzes/{quiz_id}/leaderboard"),
    ("GET", "/api/quizzes/{quiz_id}/leaderboard/stream"),
    ("GET", "/api/public/verify/{code}"),
    ("GET", "/api/public/evidence-key"),
    ("GET", "/api/public/portfolio/{handle}"),
    ("POST", "/api/public/portfolio/{handle}/ask"),
    ("GET", "/api/concepts"),
    ("GET", "/api/concepts/{slug}"),
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
}

ROUTES = sorted(
    (method.upper(), path)
    for path, ops in app.openapi()["paths"].items()
    for method in ops
)
PRIVATE = [r for r in ROUTES if r not in PUBLIC]


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def test_public_list_matches_real_routes():
    assert PUBLIC <= set(ROUTES), PUBLIC - set(ROUTES)
    assert len(PRIVATE) >= 45


@pytest.mark.parametrize("method,path", PRIVATE)
def test_private_endpoints_need_sign_in(client, method, path):
    r = client.request(method, concrete(path), json={})
    assert r.status_code == 401, f"{method} {path} answered {r.status_code} without a token"


def test_security_headers_on_errors_too(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert r.headers["X-Frame-Options"] == "DENY" and "default-src 'none'" in r.headers["Content-Security-Policy"]


def test_signup_limit_per_network(client):
    from datetime import date

    dob = date(2000, 1, 1).isoformat()
    for i in range(10):
        r = client.post("/api/auth/register", json={"name": f"User {i}", "email": f"u{i}@x.com",
                                                   "password": "Passw0rd1", "dob": dob})
        assert r.status_code == 201
    r = client.post("/api/auth/register", json={"name": "One more", "email": "u99@x.com",
                                               "password": "Passw0rd1", "dob": dob})
    assert r.status_code == 429


def test_failed_signups_do_not_count(client):
    for _ in range(12):
        client.post("/api/auth/register", json={"name": "Kid", "email": "kid@x.com", "password": "Passw0rd1",
                                               "dob": "2020-01-01"})
    r = client.post("/api/auth/register", json={"name": "Adult", "email": "adult@x.com", "password": "Passw0rd1",
                                               "dob": "2000-01-01"})
    assert r.status_code == 201


def test_no_server_error_details_leak(client):
    r = client.post("/api/auth/login", data="{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "Traceback" not in r.text
