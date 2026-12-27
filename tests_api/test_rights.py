"""What the app's own database user cannot do, even if someone takes over the app."""

from pathlib import Path

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from test_schema import add_user, judge


@pytest.fixture
def app_user(settings):
    """Connected with the same variables as the app."""
    with psycopg.connect(autocommit=True) as con:
        yield con


@pytest.fixture
def real(db):
    """A real login that an analyst called a takeover."""
    eva, ann = add_user(db, "eva", role="analyst"), add_user(db)
    login = db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, completed_at, verdict)
                          VALUES (%s, false, now(), 'allow', 'succeeded', now(), 'takeover') RETURNING id""",
                       [ann]).fetchone()[0]
    db.execute("""INSERT INTO analyst_log (analyst_id, action, attempt_id, user_id, new_verdict, note)
                  VALUES (%s, 'verdict', %s, %s, 'takeover', 'called')""", [eva, login, ann])
    return eva, ann, login


def everything(db):
    return [db.execute(f"SELECT to_jsonb(t) FROM {table} t ORDER BY id").fetchall()
            for table in ("users", "login_attempts", "analyst_log")]


def test_the_app_is_not_the_owner(app):
    with app.state.context.pool.connection() as con:
        assert con.execute("""SELECT current_user, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls
                              FROM pg_roles WHERE rolname = current_user""").fetchone() == (
            "knownlogin_app", False, False, False, False, False)
        assert con.execute("""SELECT count(*) FROM pg_class WHERE relowner = 'knownlogin_app'::regrole""").fetchone() == (0,)
        assert con.execute("""SELECT count(*) FROM pg_auth_members WHERE member = 'knownlogin_app'::regrole""").fetchone() == (0,)


@pytest.mark.parametrize("attack", [
    # Switch off the protection of the verdicts.
    "ALTER TABLE analyst_log DISABLE TRIGGER only_grows", "ALTER TABLE analyst_log DISABLE TRIGGER ALL",
    "DROP TRIGGER only_grows ON analyst_log", "DROP TRIGGER fill ON analyst_log",
    "DROP TRIGGER verdict_stays ON login_attempts", "DROP TRIGGER verdict_is_logged ON login_attempts",
    "DROP TRIGGER only_demo_users ON users", "ALTER TABLE users DISABLE TRIGGER only_demo_users", "DROP FUNCTION analyst_log_only_grows CASCADE",
    "SET session_replication_role = replica", "ALTER FUNCTION analyst_log_only_grows() RESET ALL",
    "CREATE OR REPLACE FUNCTION analyst_log_only_grows() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RETURN OLD; END'",
    # Delete or change verdicts, directly or through the accounts and logins they belong to.
    "DELETE FROM analyst_log", "TRUNCATE analyst_log", "UPDATE analyst_log SET note = 'x'",
    "UPDATE analyst_log SET deletable_at = '2026-01-01'", "DELETE FROM users", "TRUNCATE users CASCADE",
    "DELETE FROM login_attempts", "TRUNCATE login_attempts CASCADE",
    "UPDATE users SET demo = true, expires_at = '2026-01-01'",
    "INSERT INTO analyst_log (analyst_id, action, user_id, note, deletable_at) VALUES (1, 'verdict', 2, '', now())",
    "INSERT INTO analyst_log (analyst_id, action, user_id, note, at) VALUES (1, 'verdict', 2, '', '2020-01-01')",
    # Change tables, or put others in front of them.
    "ALTER TABLE users ADD x INT", "DROP TABLE analyst_log", "ALTER TABLE users OWNER TO knownlogin_app",
    "CREATE TABLE x ()", "CREATE TEMP TABLE users ()", "CREATE SCHEMA x", "DROP INDEX login_attempts_newest",
    "CREATE TRIGGER x BEFORE INSERT ON users EXECUTE FUNCTION analyst_log_fill()",
    # Get more rights.
    "UPDATE users SET role = 'analyst'", "UPDATE users SET has_logged_in = false",
    "INSERT INTO users (name, password_hash, totp_secret, has_logged_in) VALUES ('x', 'x', 'x', false)",
    "UPDATE users SET password_hash = 'x'", "SET ROLE knownlogin",
    "CREATE ROLE x", "ALTER ROLE knownlogin_app SUPERUSER", "ALTER ROLE knownlogin PASSWORD 'x'", "CREATE DATABASE x",
    "ALTER SYSTEM SET log_statement = 'all'", "SELECT * FROM pg_authid", "SELECT * FROM alembic_version",
    "COPY users TO PROGRAM 'cat'", "SELECT pg_read_file('/etc/passwd')",
])
def test_the_app_user_cannot(app_user, db, real, attack):
    before = everything(db)
    with pytest.raises(InsufficientPrivilege):
        app_user.execute(attack)
    assert everything(db) == before


@pytest.mark.parametrize("values", ["'x', 'x', 'x', 'user', false", "'x', 'x', 'x', 'analyst', false"])
def test_the_app_can_add_demo_users_only(app_user, db, values):
    with pytest.raises(InsufficientPrivilege, match="only add demo users"):
        app_user.execute(f"INSERT INTO users (name, password_hash, totp_secret, role, demo) VALUES ({values})")
    with pytest.raises(InsufficientPrivilege, match="only add demo users"):   # demo is false by default
        app_user.execute("INSERT INTO users (name, password_hash, totp_secret) VALUES ('x', 'x', 'x')")
    add_user(app_user, "visitor", demo=True, expires_at="2999-01-01")
    with pytest.raises(InsufficientPrivilege):
        app_user.execute("UPDATE users SET demo = false, expires_at = NULL")
    assert db.execute("SELECT name, demo FROM users").fetchall() == [("visitor", True)]


def correct(con, analyst, user, login, old="takeover", new="real_user"):
    con.execute("UPDATE login_attempts SET verdict = 'real_user' WHERE id = %s", [login])
    con.execute("""INSERT INTO analyst_log (analyst_id, action, attempt_id, user_id, old_verdict, new_verdict, note)
                   VALUES (%s, 'verdict', %s, %s, %s, %s, 'x')""", [analyst, login, user, old, new])


def test_a_verdict_never_changes_without_its_log_entry(app_user, db, real):
    before = everything(db)
    with pytest.raises(InsufficientPrivilege, match="needs its entry"):   # the entry from before does not count
        app_user.execute("UPDATE login_attempts SET verdict = 'real_user'")
    for wrong in ({"new": "takeover"}, {"old": None}):
        with pytest.raises(InsufficientPrivilege, match="needs its entry"), app_user.transaction():
            correct(app_user, *real, **wrong)
    assert everything(db) == before


def test_a_verdict_can_be_corrected_but_not_removed(app_user, db, real):
    with pytest.raises(RaiseException, match="not removed"):
        app_user.execute("UPDATE login_attempts SET verdict = NULL")
    with app_user.transaction():
        correct(app_user, *real)
    assert db.execute("SELECT verdict FROM login_attempts").fetchall() == [("real_user",)]


def test_the_clean_up_deletes_expired_demo_data_and_nothing_else(app_user, db, real):
    before = everything(db)
    analyst, visitor = (add_user(db, name, demo=True, expires_at="2026-01-01") for name in ("old-analyst", "old"))
    judge(db, analyst, visitor)
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome) VALUES
                  (%s, true, now(), 'reject', 'wrong_password'),
                  (NULL, true, now() - interval '2 hours', 'reject', 'wrong_password')""", [visitor])
    app_user.execute("SELECT delete_expired_demo()")
    assert everything(db) == before


def test_docker_gives_the_app_no_owner_password():
    text = Path("compose.yaml").read_text(encoding="utf-8")
    shared = text.split("x-api:")[1].split("\nx-")[0]
    api = text.split("\n  api:\n")[1].split("\n\n")[0]
    assert "PGUSER: knownlogin_app" in shared and "PGPASSWORD: ${APP_DB_PASSWORD:?" in shared
    assert "POSTGRES_PASSWORD" not in shared + api and "environment" not in api
