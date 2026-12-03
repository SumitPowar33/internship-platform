import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[1]
TEST_DB_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://intern:intern_dev_pw@localhost:5432/internship_test"
)
assert TEST_DB_URL.rstrip("/").endswith("_test"), "Tests must run against a *_test database"


def alembic_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


@pytest.fixture(scope="session")
def migrated_engine():
    """Fresh schema for the whole test run, built only through migrations."""
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    engine = create_engine(TEST_DB_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def db(migrated_engine):
    """A session whose work is rolled back after each test."""
    connection = migrated_engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def client(db):
    """API client that uses the test session; rate limits start empty."""
    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.main import app
    from app.ratelimit import login_limiter, signup_limiter
    from app.routers.portfolio import ask_per_ip, ask_per_portfolio

    limiters = (login_limiter, signup_limiter, ask_per_ip, ask_per_portfolio)
    for lim in limiters:
        lim.clear()
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    for lim in limiters:
        lim.clear()


@pytest.fixture
def make_user(db):
    """Create a user directly in the database (for roles sign-up cannot create)."""
    from app.models import User
    from app.security import hash_password

    def _make(email="student@example.com", role="student", password="Passw0rd!", is_active=True):
        user = User(
            name=email.split("@")[0].title(),
            email=email,
            password_hash=hash_password(password),
            role=role,
            is_active=is_active,
        )
        db.add(user)
        db.flush()
        return user

    return _make


@pytest.fixture
def auth_header():
    from app.security import create_access_token

    def _header(user):
        return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}

    return _header
