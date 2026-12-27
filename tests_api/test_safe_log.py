"""The log shows attacks, but never who, and never a secret."""

import dataclasses
import os
import re
import time
from pathlib import Path

import pytest
from conftest import ABROAD, HOME, PASSWORD, Browser, FakeLookup
from fastapi.testclient import TestClient
from test_account import proof
from test_mfa import wrong

from knownlogin_api import main, safe_log

LINE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ (GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|OTHER) "
                  r"(/[a-z_{}/-]*|\(file\)|\(none\)) \d{3} \d+ms")


@pytest.fixture
def settings(settings, tmp_path):
    return dataclasses.replace(settings, log_folder=tmp_path / "logs")


@pytest.fixture
def lines(settings):
    return lambda: (settings.log_folder / "requests.log").read_text(encoding="utf-8").splitlines()


def test_each_request_is_one_line_without_a_person(ann, browser, lines):
    seen = len(lines())
    one = browser()
    one.login()
    one.get("/analyst/logins?user=ann&reason=secret-text")
    one.get("/analyst/logins/12345")
    one.get("/ann-was-here/password")
    one.request("ANN", "/auth/me")
    one.get("/health")
    new = lines()[seen:]
    assert [line.split(" ")[1:4] for line in new] == [
        ["POST", "/auth/login", "200"], ["GET", "/analyst/logins", "403"],
        ["GET", "/analyst/logins/{login_id}", "403"], ["GET", "(none)", "404"], ["OTHER", "/auth/me", "405"]]
    assert all(LINE.fullmatch(line) for line in lines())


def test_attacks_are_counted_without_saying_who(ann, browser, app, lines):
    for _ in range(11):
        browser(ABROAD).login(password="wrong")
    app.state.context.log.tidy()
    # Ten tries per name in a minute, and Ann's own login was the first.
    assert lines()[-1].split(" ", 1)[1] == "COUNTS refused_logins=9 rate_limits=2"
    app.state.context.log.tidy()
    assert lines()[-1].count("COUNTS") == 1 and lines()[-2].count("COUNTS") == 0   # nothing new, no line


def test_no_log_holds_passwords_codes_tokens_secrets_or_people(ann, browser, app, db, capfd, caplog, settings):
    """Everything a person can do, and then all places where the API writes."""
    import logging
    caplog.set_level(logging.DEBUG)
    thief, one = browser(ABROAD), browser()
    signed_in = one.login().json()
    thief.login(password="typed-the-wrong-one")
    thief.login("ann@private.example", password="typed-in-the-name")
    challenge = thief.login().json()["challenge_id"]
    bad, good = wrong(ann), ann.now()
    secrets = [PASSWORD, "typed-the-wrong-one", "typed-in-the-name", bad, good, ann.secret, signed_in["csrf_token"],
               challenge, one.cookies["__Host-session"], thief.cookies["__Host-challenge"],
               settings.totp_key, os.environ["PGPASSWORD"], settings.redis_url,
               *db.execute("SELECT password_hash, totp_secret FROM users").fetchone()]
    for code in (bad, good):
        thief.post("/auth/mfa", json={"challenge_id": challenge, "code": code})
    secrets.append(thief.cookies["__Host-session"])
    one.post("/auth/login", content=f'{{"name": "{PASSWORD}"')
    one.get(f"/analyst/logins?user=ann&since={good}")
    one.change("/account/download", proof(ann, password="typed-the-wrong-one"))
    db.execute("UPDATE users SET totp_last_step = 0")
    assert one.change("/account/download", proof(ann)).status_code == 200
    db.execute("UPDATE users SET totp_last_step = 0")
    assert one.change("/account/delete", proof(ann)).status_code == 204
    app.state.context.log.tidy()
    out, err = capfd.readouterr()
    # httpx is the test's own browser. It is not part of the app.
    mine = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    everything = "\n".join([out, err, mine, *(p.read_text() for p in settings.log_folder.iterdir())])
    assert "POST /account/delete 204" in everything
    for secret in (*secrets, "ann", HOME, ABROAD, "Mozilla", "Chrome"):
        assert secret not in everything.replace("/analyst", ""), secret


def test_an_unexpected_error_is_logged_without_its_message(settings, db, caplog, lines):
    app = main.create_app(settings, FakeLookup())

    @app.get("/test/broken")
    def broken():
        with app.state.context.pool.connection() as con:
            con.execute("INSERT INTO users (name, password_hash, totp_secret, demo) VALUES ('Ann-Private', 'the-hash', 'x', true)")

    with TestClient(app):
        reply = Browser(app).get("/test/broken")
        assert (reply.status_code, reply.json()) == (500, {"detail": "Something went wrong."})
        assert reply.headers["X-Content-Type-Options"] == "nosniff"
        assert lines()[-1].split(" ")[1:4] == ["GET", "/test/broken", "500"]
    assert "psycopg.errors.CheckViolation" in caplog.text and "in broken" in caplog.text
    assert "the-hash" not in caplog.text.replace("VALUES ('Ann-Private', 'the-hash', 'x', true)", "")
    assert "Failing row" not in caplog.text


def test_size_and_age_are_limited(tmp_path, monkeypatch):
    monkeypatch.setattr(safe_log, "MAX_BYTES", 1000)
    log = safe_log.SafeLog(tmp_path)
    for _ in range(1000):
        log.write("GET /auth/me 200 1ms")
    files = sorted(tmp_path.iterdir())
    assert len(files) == safe_log.MAX_FILES and all(file.stat().st_size <= 1000 for file in files)
    for file, days in zip(files[1:], (13.9, 14.1, 20)):
        os.utime(file, (time.time() - days * 86_400,) * 2)
    log.tidy()
    assert set(files) - set(tmp_path.iterdir()) == {files[2], files[3]}
    log.close()


def test_a_quiet_day_still_ends_in_a_new_file(tmp_path):
    """Otherwise one line a week would keep an old file young for ever."""
    log = safe_log.SafeLog(tmp_path)
    log.write("GET /auth/me 200 1ms")
    log.close()
    current = tmp_path / "requests.log"
    os.utime(current, (time.time() - 86_400,) * 2)
    log = safe_log.SafeLog(tmp_path)   # after a restart too
    log.tidy()
    assert current.stat().st_size == 0 and (tmp_path / "requests.log.1").stat().st_size
    log.close()


def test_the_database_log_repeats_no_rows_or_statements(db):
    assert [db.execute(f"SHOW {name}").fetchone()[0] for name in (
        "log_error_verbosity", "log_min_error_statement", "log_statement", "log_parameter_max_length_on_error")] == [
        "terse", "panic", "none", "0"]


def test_docker_limits_every_log_and_the_server_writes_no_access_log():
    text = Path("compose.yaml").read_text(encoding="utf-8")
    assert text.count("logging: &small-log") + text.count("logging: *small-log") == 3
    assert "--no-access-log" in text
