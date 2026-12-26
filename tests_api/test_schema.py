import subprocess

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


def judge(db, analyst, user):
    return db.execute("""INSERT INTO analyst_log (analyst_id, action, user_id, note)
                         VALUES (%s, 'verdict', %s, '') RETURNING id, deletable_at""", [analyst, user]).fetchone()


def refused(db, *changes):
    for change in changes:
        with pytest.raises(psycopg.errors.RaiseException, match="only grow"):
            db.execute(change)


def test_a_real_verdict_can_never_be_changed_or_deleted(db):
    eva, ann = add_user(db, "eva", role="analyst"), add_user(db)
    assert judge(db, eva, ann)[1] is None
    # Not even after someone turns the analyst into an expired demo user.
    db.execute("UPDATE users SET demo = true, expires_at = '2026-01-01' WHERE id = %s", [eva])
    refused(db, "UPDATE analyst_log SET note = 'x'", "UPDATE analyst_log SET deletable_at = '2026-01-01'",
            "DELETE FROM analyst_log", "TRUNCATE analyst_log", "TRUNCATE users CASCADE",
            "DELETE FROM users WHERE name = 'ann'", "DELETE FROM users WHERE name = 'eva'")


def test_a_demo_verdict_goes_only_with_its_expired_visitor(db):
    def visitor(name, expires):
        analyst, user = (add_user(db, name + kind, demo=True, expires_at=expires) for kind in ("-analyst", ""))
        judge(db, analyst, user)

    visitor("old", "2026-01-01")
    visitor("new", "2999-01-01")
    refused(db, "UPDATE analyst_log SET note = 'x'", "DELETE FROM analyst_log", "TRUNCATE analyst_log",
            "DELETE FROM users WHERE name LIKE 'new%'")
    db.execute("DELETE FROM users WHERE expires_at <= now()")
    assert db.execute("""SELECT u.name FROM analyst_log l JOIN users u ON u.id = l.user_id""").fetchall() == [("new",)]


def test_a_log_entry_cannot_claim_to_be_deletable_or_mix_demo_and_real(db):
    eva, ann = add_user(db, "eva", role="analyst"), add_user(db)
    guest = add_user(db, "guest", demo=True, expires_at="2026-01-01")
    db.execute("""INSERT INTO analyst_log (analyst_id, action, user_id, note, deletable_at)
                  VALUES (%s, 'verdict', %s, '', '2026-01-01')""", [eva, ann])
    refused(db, "DELETE FROM analyst_log")
    for analyst, user in ((guest, ann), (eva, guest)):
        with pytest.raises(psycopg.errors.RaiseException, match="must not be mixed"):
            judge(db, analyst, user)


def test_migration_2_keeps_all_week_4_data(db):
    """Go back to the week 4 tables, fill them like week 4 did, and migrate."""
    subprocess.run(["alembic", "downgrade", "0001"], check=True)
    try:
        eva, ann = add_user(db, "eva", role="analyst"), add_user(db)
        old, new = (add_user(db, name, demo=True, expires_at=at)
                    for name, at in (("old", "2026-01-01"), ("new", "2999-01-01")))
        db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, completed_at,
                                                  trusted_at, verdict)
                      SELECT u, u IN (%s, %s), t, 'allow', 'succeeded', t, t, NULL
                      FROM unnest(%s::bigint[]) u, generate_series(now() - interval '2 days', now(), '6 hours') t""",
                   [old, new, [eva, ann, old, new]])
        db.execute("""INSERT INTO analyst_log (analyst_id, action, attempt_id, user_id, new_verdict, note)
                      SELECT %s, 'verdict', id, user_id, 'takeover', 'called' FROM login_attempts
                      WHERE user_id = %s""", [eva, ann])

        def everything():
            return [db.execute(f"SELECT to_jsonb(t) - 'sample' - 'deletable_at' FROM {table} t ORDER BY id").fetchall()
                    for table in ("users", "login_attempts", "analyst_log")]
        before = everything()
    finally:
        subprocess.run(["alembic", "upgrade", "head"], check=True)
    assert everything() == before and [len(rows) for rows in before] == [4, 36, 9]
    refused(db, "DELETE FROM analyst_log", "UPDATE analyst_log SET note = 'x'", "DELETE FROM users WHERE name = 'ann'")
    db.execute("DELETE FROM users WHERE expires_at <= now()")
    assert db.execute("SELECT array_agg(name ORDER BY id) FROM users").fetchone() == (["eva", "ann", "new"],)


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
