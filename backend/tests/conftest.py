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
