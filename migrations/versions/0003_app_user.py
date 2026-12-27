"""The app gets its own database user, which can do only what the app needs.

It owns nothing, so it cannot change tables or switch off triggers. It has no DELETE right: expired
demo data goes through delete_expired_demo(). A later migration that adds a column must also grant it.
"""

from alembic import op

revision = "0003"
down_revision = "0002"
TRIGGERS = ("analyst_log_fill", "analyst_log_only_grows")


def upgrade() -> None:
    op.execute("""DO $$ BEGIN
                      EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
                      EXECUTE format('GRANT CONNECT ON DATABASE %I TO knownlogin_app', current_database());
                  END $$""")
    op.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA public TO knownlogin_app")
    op.execute("GRANT SELECT ON users, login_attempts, analyst_log TO knownlogin_app")
    op.execute("""GRANT INSERT (name, password_hash, totp_secret, role, demo, expires_at),
                        UPDATE (totp_last_step, wrong_code_times, locked_until, session_version, sample)
                  ON users TO knownlogin_app""")
    op.execute("""GRANT INSERT (user_id, demo, at, ip, country, asn, device, os, browser, features, score,
                                reasons, rules_version, no_history, decision, outcome, completed_at,
                                trusted_at, failed_at, scenario),
                        UPDATE (decision, outcome, completed_at, trusted_at, failed_at, verdict)
                  ON login_attempts TO knownlogin_app""")
    # Not its time and not deletable_at: the database fills those in.
    op.execute("""GRANT INSERT (analyst_id, action, attempt_id, user_id, old_verdict, new_verdict, note)
                  ON analyst_log TO knownlogin_app""")

    op.execute("""
        CREATE FUNCTION verdict_stays() RETURNS trigger LANGUAGE plpgsql AS
        $$ BEGIN RAISE EXCEPTION 'a verdict can be corrected, but not removed'; END $$""")
    op.execute("""CREATE TRIGGER verdict_stays BEFORE UPDATE OF verdict ON login_attempts FOR EACH ROW
                  WHEN (OLD.verdict IS NOT NULL AND NEW.verdict IS NULL) EXECUTE FUNCTION verdict_stays()""")

    # Runs with the owner's rights. It takes no input, and the trigger still refuses real verdicts.
    op.execute("""
        CREATE FUNCTION delete_expired_demo() RETURNS void LANGUAGE sql SECURITY DEFINER
        SET search_path = public, pg_temp AS $$
            DELETE FROM users WHERE demo AND expires_at <= now();   -- and their logins and verdicts with them
            DELETE FROM login_attempts WHERE demo AND user_id IS NULL AND at <= now() - interval '1 hour';
        $$""")
    op.execute("REVOKE ALL ON FUNCTION delete_expired_demo() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION delete_expired_demo() TO knownlogin_app")
    # Nobody can put a table of their own in front of ours.
    for name in TRIGGERS:
        op.execute(f"ALTER FUNCTION {name}() SET search_path = public, pg_temp")


def downgrade() -> None:
    for name in TRIGGERS:
        op.execute(f"ALTER FUNCTION {name}() RESET search_path")
    op.execute("DROP FUNCTION delete_expired_demo")
    op.execute("DROP TRIGGER verdict_stays ON login_attempts")
    op.execute("DROP FUNCTION verdict_stays")
    op.execute("REVOKE ALL ON users, login_attempts, analyst_log FROM knownlogin_app")
    op.execute("REVOKE ALL ON SCHEMA public FROM knownlogin_app")
