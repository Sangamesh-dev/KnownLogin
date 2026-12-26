"""Tests run against their own Postgres and Redis, started by the test profile in compose.yaml."""

import os
import subprocess
import sys

import psycopg
import pytest
import redis

from knownlogin_api.settings import Settings

sys.path.append("tests")  # the offline test helpers, used by the match test


@pytest.fixture(scope="session")
def database():
    """An empty, migrated test database."""
    if not os.environ.get("PGDATABASE", "").endswith("_test"):
        pytest.skip("needs the test database: docker compose --profile test run --rm --build tests")
    subprocess.run(["alembic", "upgrade", "head"], check=True)


@pytest.fixture
def settings(database):
    """Clean tables and a clean Redis for every test."""
    current = Settings.from_env()
    with psycopg.connect() as con:
        con.execute("TRUNCATE users, login_attempts, analyst_log RESTART IDENTITY")
    redis.Redis.from_url(current.redis_url).flushdb()
    return current


@pytest.fixture
def db(settings):
    with psycopg.connect(autocommit=True) as con:
        yield con
