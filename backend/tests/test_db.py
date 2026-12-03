from sqlalchemy import text

from app.db import get_db


def test_get_db_connects_and_closes():
    gen = get_db()
    db = next(gen)
    assert db.execute(text("SELECT 1")).scalar() == 1
    gen.close()
