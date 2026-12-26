import psycopg
import pytest


def add_user(db, name="ann", **more):
    values = {"name": name, "password_hash": "x", "totp_secret": "x"} | more
    return db.execute(f"INSERT INTO users ({', '.join(values)}) VALUES "
                      f"({', '.join('%s' for _ in values)}) RETURNING id",
                      list(values.values())).fetchone()[0]


def test_history_lookups_use_their_indexes(db):
    user = add_user(db)
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, completed_at, trusted_at)
                  SELECT %s, false, t, 'allow', 'succeeded', t, t
                  FROM generate_series(now() - interval '200 days', now(), '1 hour') t""", [user])
    others = [add_user(db, f"user{i}") for i in range(20)]
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, failed_at)
                  SELECT u, false, t, 'reject', 'wrong_password', t FROM unnest(%s::bigint[]) u,
                  generate_series(now() - interval '40 days', now(), '1 hour') t""", [others])
    db.execute("VACUUM ANALYZE login_attempts")
    for column, index in (("trusted_at", "login_attempts_trusted"), ("failed_at", "login_attempts_failed")):
        plan = "\n".join(line for (line,) in db.execute(
            f"EXPLAIN SELECT count(*) FROM login_attempts WHERE user_id = %s AND {column} < now()"
            f" AND {column} >= now() - interval '24 hours'", [others[0]]))
        assert index in plan and "Seq Scan" not in plan
    plan = "\n".join(line for (line,) in db.execute(
        "EXPLAIN SELECT * FROM login_attempts WHERE NOT demo ORDER BY at DESC, id DESC LIMIT 50"))
    assert "login_attempts_newest" in plan and "Seq Scan" not in plan


def test_the_analyst_log_can_only_grow(db):
    user = add_user(db)
    db.execute("INSERT INTO analyst_log (analyst_id, action, user_id, note) VALUES (%s, 'unlock', %s, '')",
               [user, user])
    for change in ("UPDATE analyst_log SET note = 'x'", "DELETE FROM analyst_log"):
        with pytest.raises(psycopg.errors.RaiseException, match="only grow"):
            db.execute(change)


@pytest.mark.parametrize("bad", [
    # Trusted without ever completing, a wrong password that is trusted, an unknown decision.
    {"decision": "challenge", "outcome": "waiting_for_code", "trusted_at": "2026-01-01"},
    {"decision": "reject", "outcome": "wrong_password", "completed_at": "2026-01-01",
     "trusted_at": "2026-01-01"},
    {"decision": "maybe", "outcome": "succeeded"},
])
def test_the_database_refuses_impossible_attempts(db, bad):
    values = {"user_id": add_user(db), "demo": False, "at": "2026-01-01"} | bad
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(f"INSERT INTO login_attempts ({', '.join(values)}) VALUES "
                   f"({', '.join('%s' for _ in values)})", list(values.values()))


def test_only_demo_users_expire_and_take_their_logins_with_them(db):
    with pytest.raises(psycopg.errors.CheckViolation):
        add_user(db, "real", expires_at="2026-01-01")
    with pytest.raises(psycopg.errors.CheckViolation):
        add_user(db, "forever", demo=True)
    visitor = add_user(db, "visitor", demo=True, expires_at="2026-01-01")
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, failed_at)
                  VALUES (%s, true, now(), 'reject', 'wrong_password', now())""", [visitor])
    db.execute("DELETE FROM users WHERE id = %s", [visitor])
    assert db.execute("SELECT count(*) FROM login_attempts").fetchone() == (0,)
