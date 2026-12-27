"""Tests run against their own Postgres and Redis, started by the test profile in compose.yaml."""

import os
import sys

import psycopg
import pyotp
import pytest
import redis
from fastapi.testclient import TestClient
from owner import OWNER, alembic

sys.path.append("tests")  # the offline test helpers, used by the match test

PASSWORD = "correct horse battery"
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/143.0.0.0 Safari/537.36")
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1")
HOME, CAFE, ABROAD = "192.0.2.1", "198.51.100.7", "203.0.113.9"
PLACES = {HOME: ("NO", 100), CAFE: ("NO", 200), ABROAD: ("BR", 300)}


class FakeLookup:
    def find(self, ip):
        return PLACES.get(ip, (None, None))

    def provider(self, ip, asn):
        return {100: "Home Net", 300: "<b>Abroad</b> Net"}.get(asn)


@pytest.fixture(scope="session")
def database():
    """An empty, migrated test database."""
    if not os.environ.get("PGDATABASE", "").endswith("_test"):
        pytest.skip("needs the test database: docker compose --profile test run --rm --build tests")
    alembic("upgrade", "head")


@pytest.fixture
def settings(database, monkeypatch):
    """Clean tables and a clean Redis for every test, and no sample logins in demo mode."""
    monkeypatch.setattr("knownlogin_api.samples.USERS", {})
    from knownlogin_api.settings import Settings
    current = Settings.from_env()
    with psycopg.connect(**OWNER) as con:
        con.execute("SET session_replication_role = replica")   # the analyst log refuses this otherwise
        con.execute("TRUNCATE users, login_attempts, analyst_log RESTART IDENTITY")
        con.execute("UPDATE account_deletions SET times = '{}'")
        con.execute("UPDATE limits SET login_days = 90, log_days = 365, deletions_per_hour = 10")
    redis.Redis.from_url(current.redis_url).flushdb()
    return current


@pytest.fixture
def db(settings):
    """The owner, to prepare and check data. The app connects with fewer rights."""
    with psycopg.connect(**OWNER, autocommit=True) as con:
        yield con


@pytest.fixture
def store(settings):
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


class Browser(TestClient):
    """One browser: its own address, device and cookies, and always the right Origin."""

    def __init__(self, app, ip=HOME, agent=CHROME):
        super().__init__(app, base_url="https://testserver", client=(ip, 50000), headers={
            "Origin": app.state.context.settings.public_origin, "User-Agent": agent})

    def login(self, name="ann", password=PASSWORD, **more):
        return self.post("/auth/login", json={"name": name, "password": password} | more)

    def change(self, path, body=None):
        """A POST with the CSRF token of the session."""
        token = self.get("/auth/me").json()["csrf_token"]
        return self.post(path, json=body, headers={"X-CSRF-Token": token})


@pytest.fixture
def app(settings):
    from knownlogin_api.main import create_app
    app = create_app(settings, FakeLookup())
    with TestClient(app):
        yield app


@pytest.fixture
def browser(app):
    return lambda ip=HOME, agent=CHROME: Browser(app, ip, agent)


@pytest.fixture
def add_user(app):
    """Create a user and return the generator of its codes."""
    from knownlogin_api import users

    def add(name="ann", role="user"):
        with psycopg.connect(**OWNER) as con:   # the app may add demo users only
            _, secret = users.add(con, app.state.context.fernet, name, users.HASHER.hash(PASSWORD), role)
        return pyotp.TOTP(secret)
    return add


@pytest.fixture
def ann(add_user, browser):
    """A user with one trusted login from home."""
    codes = add_user()
    assert browser().login().json()["status"] == "signed_in"
    return codes
