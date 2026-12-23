import os
import uuid

import psycopg
import pytest
from psycopg import sql

from dispersion import db


@pytest.fixture(autouse=True)
def no_ambient_database(monkeypatch):
    """Tests use files unless they ask for the `database` fixture."""
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture
def database(monkeypatch):
    """An empty private schema on the server at DATABASE_URL, dropped after the test."""
    url = AMBIENT_URL
    if not url:
        pytest.skip("DATABASE_URL is not set")
    try:
        admin = psycopg.connect(url, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as err:
        pytest.skip(f"no database reachable: {err}")
    name = f"test_{uuid.uuid4().hex[:12]}"
    with admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.setenv("PGOPTIONS", f"-csearch_path={name}")   # libpq applies it to every connection
        try:
            with db.connect() as conn:
                db.init_schema(conn)
                conn.commit()
                yield conn
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


AMBIENT_URL = os.environ.get("DATABASE_URL")
