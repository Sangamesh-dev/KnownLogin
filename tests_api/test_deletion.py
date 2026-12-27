"""Accounts and old data go completely, newer data never, and the app cannot get around the limits."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import ABROAD, HOME, PASSWORD
from owner import OWNER, alembic
from psycopg.errors import InsufficientPrivilege, ProgramLimitExceeded, RaiseException
from test_analyst import eva  # noqa: F401
from test_rights import app_user, everything  # noqa: F401
from test_schema import add_user

LOGIN = """INSERT INTO login_attempts (user_id, demo, at, ip, decision, outcome, completed_at, trusted_at)
           VALUES (%s, false, now() - %s::interval, '192.0.2.77', 'allow', 'succeeded', now(), now()) RETURNING id"""


def add_login(db, user, age="1 day"):
    return db.execute(LOGIN, [user, age]).fetchone()[0]


def add_verdict(db, analyst, user, login, age="0 days", note="called ann"):
    return db.execute("""INSERT INTO analyst_log (at, analyst_id, action, attempt_id, user_id, new_verdict, note)
                         VALUES (now() - %s::interval, %s, 'verdict', %s, %s, 'takeover', %s) RETURNING id""",
                      [age, analyst, login, user, note]).fetchone()[0]


def ids(db, table):
    return [number for (number,) in db.execute(f"SELECT id FROM {table} ORDER BY id")]


def log(db):
    return db.execute("""SELECT analyst_id, former_analyst, user_id, attempt_id, action, new_verdict, note
                         FROM analyst_log ORDER BY id""").fetchall()


# --- one account ---

def test_deleting_an_account_leaves_nothing_that_identifies_it(app_user, db):  # noqa: F811
    eva, ann, bob = add_user(db, "eva", role="analyst"), add_user(db, "ann-the-user"), add_user(db, "bob")
    logins = {who: add_login(db, who) for who in (ann, bob)}
    for who in (ann, bob):
        add_verdict(db, eva, who, logins[who], note=f"called {who}")
    others = db.execute("SELECT to_jsonb(u) FROM users u WHERE id <> %s ORDER BY id", [ann]).fetchall()
    app_user.execute("SELECT delete_account(%s)", [ann])
    assert db.execute("SELECT to_jsonb(u) FROM users u ORDER BY id").fetchall() == others
    assert ids(db, "login_attempts") == [logins[bob]]
    assert log(db) == [(eva, None, None, None, "verdict", "takeover", ""),
                       (eva, None, bob, logins[bob], "verdict", "takeover", f"called {bob}")]
    assert "ann-the-user" not in str(everything(db)) and "called 2" not in str(everything(db))


def test_only_normal_accounts_can_be_deleted_by_the_app(app_user, db):  # noqa: F811
    add_user(db, "eva", role="analyst")
    add_user(db, "guest", demo=True, expires_at="2999-01-01")
    before = everything(db)
    for who in (1, 2, 999, None):
        with pytest.raises(RaiseException, match="normal user"):
            app_user.execute("SELECT delete_account(%s)", [who])
    assert everything(db) == before


def test_the_database_stops_after_ten_deletions_in_an_hour(app_user, db):  # noqa: F811
    users = [add_user(db, f"user{n}") for n in range(13)]
    for who in users[:10]:
        app_user.execute("SELECT delete_account(%s)", [who])
    with pytest.raises(ProgramLimitExceeded):
        app_user.execute("SELECT delete_account(%s)", [users[10]])
    assert ids(db, "users") == users[10:]
    db.execute("UPDATE account_deletions SET times = ARRAY(SELECT t - interval '59 minutes' FROM unnest(times) t)")
    with pytest.raises(ProgramLimitExceeded):
        app_user.execute("SELECT delete_account(%s)", [users[10]])
    db.execute("UPDATE account_deletions SET times = ARRAY(SELECT t - interval '61 minutes' FROM unnest(times) t)")
    app_user.execute("SELECT delete_account(%s)", [users[10]])
    assert db.execute("SELECT cardinality(times) FROM account_deletions").fetchone() == (1,)


@pytest.mark.parametrize("isolation", ["READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"])
def test_many_connections_at_once_cannot_delete_more(db, isolation):
    users = [add_user(db, f"user{n}") for n in range(40)]

    def attack(mine):
        with psycopg.connect(autocommit=True) as con:
            for who in mine:
                try:
                    with con.transaction():
                        con.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation}")
                        con.execute("SELECT count(*) FROM users")   # takes its picture of the data now
                        con.execute("SELECT delete_account(%s)", [who])
                except psycopg.Error:
                    pass

    with ThreadPoolExecutor(8) as threads:
        list(threads.map(attack, [users[n::8] for n in range(8)]))
    assert 30 <= len(ids(db, "users")) < 40


def test_a_transaction_kept_open_does_not_reset_the_hour(app_user, db):  # noqa: F811
    """Inside one transaction now() stands still. The function must use the real clock."""
    users = [add_user(db, f"user{n}") for n in range(11)]
    with app_user.transaction():
        start = app_user.execute("SELECT now()").fetchone()[0]
        app_user.execute("SELECT pg_sleep(0.2)")
        app_user.execute("SELECT delete_account(%s)", [users[0]])
    assert db.execute("SELECT times[1] > %s + interval '0.1 seconds' FROM account_deletions", [start]).fetchone()[0]


@pytest.mark.parametrize("attack", [
    "UPDATE limits SET deletions_per_hour = 1000", "UPDATE limits SET login_days = 30", "DELETE FROM limits",
    "INSERT INTO limits DEFAULT VALUES", "TRUNCATE limits", "ALTER TABLE limits DROP COLUMN log_days",
    "SELECT * FROM account_deletions", "UPDATE account_deletions SET times = '{}'", "DELETE FROM account_deletions",
    "SELECT remove_analyst('eva')", "DROP FUNCTION delete_account", "ALTER FUNCTION delete_account SECURITY INVOKER",
    "CREATE OR REPLACE FUNCTION delete_old_logins() RETURNS void LANGUAGE sql AS 'DELETE FROM users'",
    "INSERT INTO analyst_log (former_analyst, action, note) VALUES (gen_random_uuid(), 'verdict', '')",
    "UPDATE analyst_log SET user_id = NULL, note = ''", "UPDATE users SET created_at = now()",
    "UPDATE login_attempts SET at = '2020-01-01'",
])
def test_the_app_cannot_touch_the_limits(app_user, db, attack):  # noqa: F811
    eva, ann = add_user(db, "eva", role="analyst"), add_user(db)
    add_verdict(db, eva, ann, add_login(db, ann))
    before = everything(db), db.execute("SELECT * FROM limits").fetchall()
    with pytest.raises(InsufficientPrivilege):
        app_user.execute(attack)
    assert (everything(db), db.execute("SELECT * FROM limits").fetchall()) == before


# --- old data ---

def test_the_clean_up_deletes_old_logins_and_never_newer_ones(app_user, db):  # noqa: F811
    eva, ann = add_user(db, "eva", role="analyst"), add_user(db)
    old, gone, *kept = (add_login(db, ann, age) for age in (
        "400 days", "90 days 1 minute", "89 days 23 hours 59 minutes", "31 days", "1 second", "-1 day"))
    nobody = [db.execute("""INSERT INTO login_attempts (demo, at, decision, outcome)
                            VALUES (false, now() - %s::interval, 'reject', 'wrong_password') RETURNING id""",
                         [age]).fetchone()[0] for age in ("91 days", "89 days")]
    forgotten = add_verdict(db, eva, ann, old, "366 days")
    unlinked, whole = add_verdict(db, eva, ann, gone, "364 days"), add_verdict(db, eva, ann, kept[0])
    before = {row[0]: row[1] for row in db.execute("SELECT id, to_jsonb(a) FROM login_attempts a")}
    for _ in range(2):   # a second run changes nothing more
        app_user.execute("SELECT delete_old_logins()")
        assert ids(db, "login_attempts") == sorted([*kept, nobody[1]])
        assert ids(db, "analyst_log") == [unlinked, whole] and forgotten not in ids(db, "analyst_log")
        assert db.execute("SELECT attempt_id, user_id, note FROM analyst_log ORDER BY id").fetchall() == [
            (None, ann, "called ann"), (kept[0], ann, "called ann")]
    assert all(before[number] == row for number, row in db.execute("SELECT id, to_jsonb(a) FROM login_attempts a"))
    assert ids(db, "users") == [eva, ann]


def test_the_clean_up_leaves_demo_data_to_its_own_clean_up(app_user, db):  # noqa: F811
    guest = add_user(db, "guest", demo=True, expires_at="2999-01-01")
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome)
                  VALUES (%s, true, now() - interval '400 days', 'reject', 'wrong_password')""", [guest])
    app_user.execute("SELECT delete_old_logins()")
    assert len(ids(db, "login_attempts")) == 1


def test_a_large_first_clean_up_goes_in_parts(app_user, db):  # noqa: F811
    db.execute("""INSERT INTO login_attempts (demo, at, decision, outcome)
                  SELECT false, now() - interval '100 days' - n * interval '1 minute', 'reject', 'wrong_password'
                  FROM generate_series(1, 10005) n""")
    app_user.execute("SELECT delete_old_logins()")
    assert len(ids(db, "login_attempts")) == 5
    app_user.execute("SELECT delete_old_logins()")
    assert not ids(db, "login_attempts")


def test_the_running_app_cleans_up(app, db):
    from knownlogin_api import demo
    ann = add_user(db)
    add_login(db, ann, "91 days")
    kept = add_login(db, ann, "89 days")
    demo.delete_expired(app.state.context.pool)
    assert ids(db, "login_attempts") == [kept]


def test_the_owner_cannot_shorten_the_log_by_mistake(db):
    eva, ann = add_user(db, "eva", role="analyst"), add_user(db)
    login = add_login(db, ann)
    add_verdict(db, eva, ann, login)
    for change in ("DELETE FROM analyst_log", "UPDATE analyst_log SET note = ''", "UPDATE analyst_log SET note = 'x'",
                   "UPDATE analyst_log SET new_verdict = 'real_user'", "UPDATE analyst_log SET at = '2020-01-01'",
                   "UPDATE analyst_log SET analyst_id = user_id", "UPDATE analyst_log SET user_id = NULL",
                   "UPDATE analyst_log SET user_id = analyst_id"):
        with pytest.raises(RaiseException, match="only grow"):
            db.execute(change)


def test_the_limits_come_from_the_settings_of_the_migration_step(db, monkeypatch):
    def limits():
        return db.execute("SELECT login_days, log_days, deletions_per_hour FROM limits").fetchone()

    for days, log_days, most in (("30", "30", "1"), ("120", "400", "3")):
        monkeypatch.setenv("LOGIN_RETENTION_DAYS", days)
        monkeypatch.setenv("LOG_RETENTION_DAYS", log_days)
        monkeypatch.setenv("ACCOUNT_DELETIONS_PER_HOUR", most)
        alembic("upgrade", "head")
        assert limits() == (int(days), int(log_days), int(most))
    for name, bad in (("LOGIN_RETENTION_DAYS", "29"), ("LOGIN_RETENTION_DAYS", "0"), ("LOGIN_RETENTION_DAYS", "soon"),
                      ("LOG_RETENTION_DAYS", "119"), ("ACCOUNT_DELETIONS_PER_HOUR", "-1")):
        with monkeypatch.context() as wrong:
            wrong.setenv(name, bad)
            with pytest.raises(subprocess.CalledProcessError):
                alembic("upgrade", "head")
        assert limits() == (120, 400, 3)
    for name in ("LOGIN_RETENTION_DAYS", "LOG_RETENTION_DAYS", "ACCOUNT_DELETIONS_PER_HOUR"):
        monkeypatch.setenv(name, "")
    alembic("upgrade", "head")
    assert limits() == (90, 365, 10)
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("UPDATE limits SET log_days = 89")


# --- analysts ---

def remove(name, again=None, **login):
    return subprocess.run([sys.executable, "-m", "knownlogin_api.remove_analyst", name], input=again or name,
                          capture_output=True, text=True, env=os.environ | login)


def test_a_removed_analyst_keeps_one_id_for_all_their_actions(db):
    eva, max_, ann, bob = (add_user(db, name, role=role) for name, role in (
        ("eva", "analyst"), ("max", "analyst"), ("ann", "user"), ("bob", "user")))
    logins = [add_login(db, who) for who in (ann, bob, eva)]
    add_verdict(db, eva, ann, logins[0])
    add_verdict(db, max_, ann, logins[0])
    add_verdict(db, eva, bob, logins[1])
    add_verdict(db, max_, eva, logins[2], note="a verdict about eva")
    owner = {"PGUSER": OWNER["user"], "PGPASSWORD": OWNER["password"]}
    for wrong in (remove("eva", "ava", **owner), remove("ann", **owner), remove("nobody", **owner), remove("eva")):
        assert wrong.returncode and not wrong.stdout.count("Removed") and "Traceback" not in wrong.stderr
    assert len(ids(db, "users")) == 4
    done = remove("Eva", "eva", **owner)
    first, second, third, fourth = log(db)
    alias = first[1]
    assert alias is not None and str(alias) in done.stdout
    assert first == (None, alias, ann, logins[0], "verdict", "takeover", "called ann")
    assert second == (max_, None, ann, logins[0], "verdict", "takeover", "called ann")
    assert third[:3] == (None, alias, bob)
    assert fourth == (max_, None, None, None, "verdict", "takeover", "")
    assert ids(db, "users") == [max_, ann, bob] and "eva" not in str(everything(db))


def test_analysts_see_the_id_of_a_removed_analyst(eva, ann, db):  # noqa: F811
    zoe = add_user(db, "zoe", role="analyst")
    login, user = db.execute("SELECT id, user_id FROM login_attempts ORDER BY id LIMIT 1").fetchone()
    add_verdict(db, zoe, user, login)
    alias = db.execute("SELECT remove_analyst('zoe')").fetchone()[0]
    [entry] = eva.get(f"/analyst/logins/{login}").json()["log"]
    assert entry["analyst"] == f"Removed analyst {str(alias)[:8]}"


# --- what an empty history does ---

def age_account(db, days):
    db.execute("UPDATE users SET created_at = now() - make_interval(days => %s) WHERE name = 'ann'", [days])


def test_an_old_account_without_history_needs_a_code(ann, browser, db):
    age_account(db, 91)
    db.execute("UPDATE login_attempts SET at = at - interval '91 days'")
    db.execute("SELECT delete_old_logins()")
    assert not ids(db, "login_attempts")
    for place in (HOME, ABROAD):
        thief = browser(place)
        reply = thief.login().json()
        assert reply["status"] == "code_needed" and thief.get("/auth/me").status_code == 401
    assert db.execute("""SELECT DISTINCT score, no_history, decision, outcome FROM login_attempts""").fetchall() == [
        (0, True, "challenge", "waiting_for_code")]
    person = browser()
    challenge = person.login(password=PASSWORD).json()["challenge_id"]
    assert person.post("/auth/mfa", json={"challenge_id": challenge, "code": ann.now()}).status_code == 200
    assert browser().login().json()["status"] == "signed_in"   # the history has begun again


@pytest.mark.parametrize("days, status", [(0, "signed_in"), (5, "signed_in"), (29, "signed_in"), (31, "code_needed")])
def test_only_a_new_account_makes_its_first_login_without_a_code(add_user, browser, db, days, status):
    add_user()
    age_account(db, days)
    assert browser().login().json()["status"] == status


@pytest.mark.parametrize("at_first, later", [(90, 90), (30, 365), (30, 90)])
def test_a_deleted_history_needs_a_code_whatever_the_limit_is_now(ann, browser, db, at_first, later):
    """The limit is no proof: it may have been shorter when the logins were deleted."""
    db.execute("UPDATE login_attempts SET at = at - make_interval(days => %s)", [at_first + 1])
    db.execute("UPDATE limits SET login_days = %s", [at_first])
    db.execute("SELECT delete_old_logins()")
    assert not ids(db, "login_attempts")
    db.execute("UPDATE limits SET login_days = %s", [later])
    assert browser(ABROAD).login().json()["status"] == "code_needed"   # also while the account counts as new
    age_account(db, at_first + 10)
    assert browser(ABROAD).login().json()["status"] == "code_needed"


def test_a_thief_judged_on_the_only_login_cannot_just_come_back(add_user, browser, eva, db):  # noqa: F811
    codes = add_user("bob")
    thief = browser(ABROAD)
    assert thief.login("bob").json()["status"] == "signed_in"   # the known gap: the first login of a new account
    login = db.execute("SELECT max(id) FROM login_attempts").fetchone()[0]
    assert eva.change(f"/analyst/logins/{login}/verdict", {"verdict": "takeover", "note": "not bob"}).status_code == 200
    assert thief.get("/auth/me").status_code == 401
    for _ in range(2):
        assert thief.login("bob").json()["status"] == "code_needed"
    person = browser()
    challenge = person.login("bob").json()["challenge_id"]
    assert person.post("/auth/mfa", json={"challenge_id": challenge, "code": codes.now()}).status_code == 200


def test_only_a_completed_login_counts_as_one(add_user, browser, db):
    def remembered():
        return db.execute("SELECT has_logged_in FROM users").fetchone()[0]

    codes = add_user(role="analyst")
    assert browser().login(password="wrong").status_code == 401
    person = browser()
    challenge = person.login().json()["challenge_id"]
    assert not remembered()
    assert person.post("/auth/mfa", json={"challenge_id": challenge, "code": codes.now()}).status_code == 200
    assert remembered()


def test_the_migration_fills_it_in_for_existing_users(db):
    alembic("downgrade", "0004")
    try:
        used, judged, tried, never = (add_user(db, name) for name in ("used", "judged", "tried", "never"))
        db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, completed_at, trusted_at, verdict)
                      VALUES (%s, false, now(), 'allow', 'succeeded', now(), now(), NULL),
                             (%s, false, now(), 'allow', 'succeeded', now(), NULL, 'takeover'),
                             (%s, false, now(), 'reject', 'wrong_password', NULL, NULL, NULL),
                             (%s, false, now(), 'challenge', 'waiting_for_code', NULL, NULL, NULL)""",
                   [used, judged, tried, tried])
    finally:
        alembic("upgrade", "head")
    assert db.execute("SELECT name, has_logged_in FROM users ORDER BY id").fetchall() == [
        ("used", True), ("judged", True), ("tried", False), ("never", False)]
