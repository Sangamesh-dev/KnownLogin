import dataclasses
import logging
import shutil
from ipaddress import ip_network

import psycopg
import pytest
from conftest import ABROAD, CAFE, CHROME, HOME, IPHONE, PASSWORD, Browser, FakeLookup
from fastapi.testclient import TestClient
from owner import OWNER

from knownlogin_api import client, main, passwords, rules, users


def attempts(db):
    cursor = db.execute("SELECT * FROM login_attempts ORDER BY id")
    names = [column.name for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


# --- decisions and what is saved ---

def test_a_first_login_is_allowed_and_marked_no_history(add_user, browser, db):
    add_user()
    assert browser().login().json()["status"] == "signed_in"
    [saved] = attempts(db)
    assert (saved["decision"], saved["outcome"], saved["score"]) == ("allow", "succeeded", 0)
    assert saved["no_history"] is True and saved["rules_version"] == "1.0.0"
    assert (saved["ip"], saved["country"], saved["asn"]) == (HOME, "NO", 100)
    assert (saved["device"], saved["os"], saved["browser"]) == ("desktop", "Windows", "Chrome")
    assert saved["trusted_at"] == saved["completed_at"] == saved["at"]


def test_a_first_login_is_never_challenged_whatever_it_scores(add_user, app, browser, db):
    """With today's rules it cannot reach 45, so this lowers the threshold."""
    context = app.state.context
    app.state.context = dataclasses.replace(context, rules=dataclasses.replace(context.rules, threshold=25))
    add_user()
    for _ in range(3):
        browser().login(password="wrong")
    assert browser().login().json()["status"] == "signed_in"
    assert (attempts(db)[-1]["score"], attempts(db)[-1]["no_history"]) == (25, True)


def test_a_usual_login_is_allowed(ann, browser, db):
    assert browser().login().json()["status"] == "signed_in"
    saved = attempts(db)[-1]
    assert (saved["score"], saved["reasons"], saved["no_history"]) == (0, [], False)
    assert saved["features"]["prior_successes"] == 1


def test_a_risky_login_gets_no_session_and_is_not_trusted(ann, browser, db):
    thief = browser(ABROAD)
    reply = thief.login()
    assert reply.json()["status"] == "code_needed"
    assert set(reply.cookies) == {"__Host-challenge"}
    assert thief.get("/auth/me").status_code == 401
    saved = attempts(db)[-1]
    assert (saved["score"], saved["decision"], saved["outcome"]) == (65, "challenge", "waiting_for_code")
    assert saved["reasons"] == ["NEW_COUNTRY", "NEW_NETWORK", "NEW_IP"]
    assert saved["trusted_at"] is None and saved["completed_at"] is None


def test_the_threshold_is_45(ann, browser, db):
    """25 + 20 = 45 asks for a code; 15 + 10 = 25 does not."""
    assert browser(CAFE).login().json()["status"] == "signed_in"
    assert browser(CAFE, IPHONE).login().json()["status"] == "signed_in"   # 20 + 15 = 35
    db.execute("DELETE FROM login_attempts WHERE id > 1")
    for _ in range(3):
        browser().login(password="wrong")
    db.execute("UPDATE login_attempts SET os = NULL, browser = NULL WHERE id = 1")
    assert browser(HOME, IPHONE).login().json()["status"] == "code_needed"
    assert attempts(db)[-1]["score"] == 45


def test_the_reply_does_not_explain_the_score(ann, browser):
    reply = browser(ABROAD).login().text.lower()
    assert "score" not in reply and "country" not in reply and "reason" not in reply


def test_an_analyst_always_needs_a_code(add_user, browser):
    add_user("eva", "analyst")
    assert browser().login("eva").json()["status"] == "code_needed"


# --- wrong passwords ---

def test_unknown_user_and_wrong_password_look_the_same(ann, browser, db, monkeypatch):
    checks = []
    real = passwords.HASHER.verify
    monkeypatch.setattr(passwords, "HASHER", type("Counting", (), {
        "verify": lambda self, saved, given: checks.append(1) or real(saved, given)})())
    wrong, unknown = browser().login(password="wrong"), browser().login("nobody", "wrong")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.content == unknown.content and list(wrong.headers) == list(unknown.headers)
    assert checks == [1, 1]   # the same slow work, so the time gives nothing away
    first, second = attempts(db)[-2:]
    assert first["outcome"] == second["outcome"] == "wrong_password"
    assert first["failed_at"] and second["failed_at"]
    assert first["user_id"] == 1 and second["user_id"] is None
    # People sometimes type their password in the name field, so an unknown name is not kept.
    assert "nobody" not in str(second)


def test_wrong_passwords_count_as_failures(ann, browser, db):
    for _ in range(3):
        browser().login(password="wrong")
    assert browser().login().json()["status"] == "signed_in"
    assert attempts(db)[-1]["reasons"] == ["FAILED_BURST"]


def test_the_name_ignores_case_and_outer_spaces(ann, browser):
    assert browser().login("  ANN ").json()["status"] == "signed_in"


# --- nothing from the client is believed ---

@pytest.mark.parametrize("extra", [{"ip": HOME}, {"country": "NO"}, {"device": "desktop"},
                                   {"score": 0}, {"scenario": "usual"}])
def test_extra_fields_are_refused(ann, browser, extra):
    assert browser(ABROAD).login(**extra).status_code == 422


def test_a_forwarded_address_is_ignored_without_a_proxy(ann, browser, db):
    thief = browser(ABROAD)
    thief.headers["X-Forwarded-For"] = HOME
    assert thief.login().json()["status"] == "code_needed"
    assert attempts(db)[-1]["ip"] == ABROAD


@pytest.mark.parametrize("lines", [[f"{HOME}, {ABROAD}"], [HOME, ABROAD]])   # some proxies add a line
def test_a_forwarded_address_counts_from_a_trusted_proxy(settings, add_user, db, lines):
    proxied = dataclasses.replace(settings, trusted_proxies=(ip_network("10.0.0.0/8"),))
    app = main.create_app(proxied, FakeLookup())
    add_user()
    with TestClient(app):
        behind = Browser(app, "10.0.0.5")
        behind.post("/auth/login", json={"name": "ann", "password": PASSWORD},
                    headers=[("X-Forwarded-For", line) for line in lines])
    assert attempts(db)[-1]["ip"] == ABROAD


# --- sessions ---

def test_the_session_cookie_is_locked_down(ann, browser, store):
    reply = browser().login()
    [cookie] = [c for c in reply.headers.get_list("set-cookie") if c.startswith("__Host-session=")]
    parts = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite=strict", "path=/", "max-age=1800"} <= parts
    token = reply.cookies["__Host-session"]
    keys = store.keys("session:*")
    assert keys and all(0 < store.ttl(key) <= 1800 for key in keys)
    assert token not in str(keys) + str([store.get(key) for key in keys])


def test_a_session_ends_when_it_expires_or_the_user_is_told_to_leave(ann, browser, db, store):
    one = browser()
    one.login()
    assert one.get("/auth/me").json()["name"] == "ann"
    db.execute("UPDATE users SET session_version = session_version + 1")
    assert one.get("/auth/me").status_code == 401
    one.login()
    store.flushdb()
    assert one.get("/auth/me").status_code == 401


def test_logout_ends_the_session_on_the_server(ann, browser):
    one = browser()
    one.login()
    stolen = one.cookies["__Host-session"]
    assert one.change("/auth/logout").status_code == 204
    other = browser()
    other.cookies.set("__Host-session", stolen)
    assert other.get("/auth/me").status_code == 401


@pytest.mark.parametrize("token", [None, "", "wrong", "\u00e9".encode("latin-1")])
def test_a_change_needs_the_csrf_token(ann, browser, token):
    one = browser()
    one.login()
    headers = {} if token is None else {"X-CSRF-Token": token}
    assert one.post("/auth/logout", headers=headers).status_code == 403
    assert one.get("/auth/me").status_code == 200


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example", "http://localhost:8000.evil.example"])
def test_other_sites_cannot_post(ann, browser, origin):
    one = browser()
    del one.headers["Origin"]
    headers = {"Origin": origin} if origin else {}
    reply = one.post("/auth/login", json={"name": "ann", "password": PASSWORD}, headers=headers)
    assert reply.status_code == 403 and not reply.cookies


# --- limits and odd input ---

def test_too_many_tries_from_one_address(browser):
    codes = [browser().login(f"user{n}", "wrong").status_code for n in range(21)]
    assert codes == [401] * 20 + [429]
    assert browser(CAFE).login("user1", "wrong").status_code == 401


def test_a_whole_ipv6_network_shares_one_limit(app, db):
    def tries(network, count):
        return [Browser(app, f"{network}::{n + 1:x}").login(f"nobody{network[-1]}{n}").status_code for n in range(count)]

    assert tries("2001:db8:1:2", 21) == [401] * 20 + [429]
    assert tries("2001:db8:1:3", 1) == [401]   # the next network has its own limit
    assert db.execute("SELECT count(DISTINCT ip) FROM login_attempts").fetchone() == (21,)   # saved in full


@pytest.mark.parametrize("name", ["ann", "nobody"])
def test_too_many_tries_on_one_name(ann, browser, name, store):
    store.flushdb()
    replies = [browser(f"192.0.2.{n + 10}").login(name, "wrong") for n in range(11)]
    assert [r.status_code for r in replies] == [401] * 10 + [429]
    assert 0 < int(replies[-1].headers["Retry-After"]) <= 60
    assert name not in str(store.keys("*"))


@pytest.mark.parametrize("name, password", [
    ("ann", "\ud800"), ("\ud800", "x"), ("ann\x00", "x"), ("ann", "x\x00"), ("", "x"), ("ann", ""),
    ("a" * 101, "x"), ("ann", "secret-" * 200), (["ann"], "x"), ("ann", {"secret-": 1}),
])
def test_odd_input_is_refused_and_never_repeated(ann, app, name, password):
    import json
    one = Browser(app)
    reply = one.post("/auth/login", content=json.dumps({"name": name, "password": password}),
                     headers={"Content-Type": "application/json"})
    assert reply.status_code == 422
    assert "secret-" not in reply.text and "input" not in reply.text


def test_a_huge_body_is_refused(app):
    one = Browser(app)
    assert one.post("/auth/login", content=b"x" * 20_000).status_code == 413
    assert one.post("/auth/login", content=iter([b"x" * 20_000])).status_code == 411


def test_secrets_never_reach_the_logs(ann, browser, caplog, db):
    caplog.set_level(logging.DEBUG)
    one = browser()
    csrf = one.login().json()["csrf_token"]
    browser().login(password="my-wrong-password")
    challenge = browser(ABROAD).login()
    logged = caplog.text
    for secret in (PASSWORD, "my-wrong-password", csrf, one.cookies["__Host-session"], ann.secret,
                   challenge.cookies["__Host-challenge"], challenge.json()["challenge_id"]):
        assert secret not in logged


# --- failures of the parts around it ---

def test_without_redis_nobody_gets_in(settings, add_user, db):
    add_user()
    app = main.create_app(dataclasses.replace(settings, redis_url="redis://127.0.0.1:1/0"), FakeLookup())
    with TestClient(app):
        reply = Browser(app).login()
        assert reply.status_code == 503 and not reply.cookies
        assert Browser(app).get("/health").status_code == 503
    assert attempts(db) == []


def test_if_redis_fails_while_saving_the_session_nothing_is_trusted(ann, browser, app, monkeypatch, db):
    from redis.exceptions import ConnectionError

    from knownlogin_api import tokens

    def broken(*args):
        raise ConnectionError
    monkeypatch.setattr(tokens, "put", broken)
    before = attempts(db)
    reply = browser().login()
    assert reply.status_code == 503 and not reply.cookies
    assert attempts(db) == before


def test_without_postgres_nobody_gets_in(app, browser, monkeypatch):
    def broken(*args, **kwargs):
        raise psycopg.OperationalError("server at secret-host is down")
    monkeypatch.setattr(app.state.context.pool, "connection", broken)
    reply = browser().login()
    assert reply.status_code == 503 and "secret-host" not in reply.text


def test_too_many_password_checks_at_once_are_refused(ann, browser, monkeypatch):
    from threading import BoundedSemaphore
    busy = BoundedSemaphore(1)
    busy.acquire()
    monkeypatch.setattr(passwords, "SLOTS", busy)
    monkeypatch.setattr(passwords, "WAIT_SECONDS", 0.01)
    assert browser().login().status_code == 503


def test_health(browser):
    assert browser().get("/health").json() == {"status": "ok"}


def test_replies_are_never_cached(browser):
    assert browser().get("/health").headers["Cache-Control"] == "no-store"


# --- startup ---

def test_changed_rules_stop_startup(settings, tmp_path, monkeypatch):
    folder = tmp_path / "live"
    shutil.copytree(rules.LIVE_FOLDER, folder)
    changed = (folder / "rules.json").read_text().replace('"weight": 40', '"weight": 4')
    (folder / "rules.json").write_text(changed)
    monkeypatch.setattr(rules, "LIVE_FOLDER", folder)
    with pytest.raises(rules.RulesError), TestClient(main.create_app(settings, FakeLookup())):
        pass


def test_missing_ip_files_stop_startup_in_normal_mode(settings, tmp_path):
    missing = dataclasses.replace(settings, country_file=tmp_path / "none.mmdb")
    with pytest.raises(client.IpFileError), TestClient(main.create_app(missing)):
        pass


# --- creating users ---

def test_the_user_command(settings, db, monkeypatch, capsys):
    monkeypatch.setenv("PGUSER", OWNER["user"])
    monkeypatch.setenv("PGPASSWORD", OWNER["password"])
    monkeypatch.setattr(users.getpass, "getpass", lambda prompt: PASSWORD)
    users.main(["Eva", "--analyst"])
    shown = capsys.readouterr().out
    assert "otpauth://totp/KnownLogin:eva?secret=" in shown and PASSWORD not in shown
    [(name, role, saved, secret)] = db.execute(
        "SELECT name, role, password_hash, totp_secret FROM users").fetchall()
    assert (name, role) == ("eva", "analyst") and saved.startswith("$argon2id$")
    assert secret not in shown and shown.split("secret=")[1][:32] not in secret
    with pytest.raises(SystemExit, match="already"):
        users.main(["eva"])
    monkeypatch.setattr(users.getpass, "getpass", lambda prompt: "short")
    with pytest.raises(SystemExit, match="12"):
        users.main(["bob"])
