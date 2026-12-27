"""The app can add demo users only, and cannot change a verdict without writing it in the log.

Real users and analysts are created by the owner: see src/knownlogin_api/users.py.
"""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION only_demo_users() RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS
        $$ BEGIN
            RAISE EXCEPTION 'the app can only add demo users' USING ERRCODE = 'insufficient_privilege';
        END $$""")
    op.execute("""CREATE TRIGGER only_demo_users BEFORE INSERT ON users FOR EACH ROW
                  WHEN (current_user = 'knownlogin_app' AND NOT NEW.demo) EXECUTE FUNCTION only_demo_users()""")
    # Checked at the end of the transaction, because the app saves the verdict first. now() is the start of the
    # transaction, and the app cannot choose the time of a log entry, so an older entry does not count.
    op.execute("""
        CREATE FUNCTION verdict_is_logged() RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
        BEGIN
            IF NOT EXISTS (SELECT FROM analyst_log WHERE attempt_id = NEW.id AND at >= now()
                           AND new_verdict = NEW.verdict AND old_verdict IS NOT DISTINCT FROM OLD.verdict) THEN
                RAISE EXCEPTION 'a verdict needs its entry in the log' USING ERRCODE = 'insufficient_privilege';
            END IF;
            RETURN NULL;
        END $$""")
    op.execute("""CREATE CONSTRAINT TRIGGER verdict_is_logged AFTER UPDATE OF verdict ON login_attempts
                  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.verdict IS DISTINCT FROM OLD.verdict)
                  EXECUTE FUNCTION verdict_is_logged()""")


def downgrade() -> None:
    op.execute("DROP TRIGGER verdict_is_logged ON login_attempts")
    op.execute("DROP FUNCTION verdict_is_logged")
    op.execute("DROP TRIGGER only_demo_users ON users")
    op.execute("DROP FUNCTION only_demo_users")
