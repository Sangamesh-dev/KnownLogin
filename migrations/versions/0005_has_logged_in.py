"""Remember for each user whether they ever completed a login, even after those logins are deleted.

An empty history alone does not say "new account": old logins are deleted, and a takeover leaves the history.
"""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    # The app may read it (0003 gives it the whole table) but not write it.
    op.execute("ALTER TABLE users ADD has_logged_in BOOLEAN NOT NULL DEFAULT false")
    # Logins are kept for 30 days or more. If those of an account are gone already, it is older than that,
    # and then it needs a code anyway.
    op.execute("""UPDATE users SET has_logged_in = true WHERE EXISTS (
                      SELECT FROM login_attempts WHERE user_id = users.id AND outcome = 'succeeded')""")
    # In the database, so that no way to complete a login can forget it. With the owner's rights.
    op.execute("""
        CREATE FUNCTION remember_login() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = public, pg_temp AS $$
        BEGIN
            UPDATE users SET has_logged_in = true WHERE id = NEW.user_id AND NOT has_logged_in;
            RETURN NULL;
        END $$""")
    op.execute("""CREATE TRIGGER remember_login AFTER INSERT OR UPDATE OF outcome ON login_attempts FOR EACH ROW
                  WHEN (NEW.outcome = 'succeeded') EXECUTE FUNCTION remember_login()""")


def downgrade() -> None:
    op.execute("DROP TRIGGER remember_login ON login_attempts")
    op.execute("DROP FUNCTION remember_login")
    op.execute("ALTER TABLE users DROP has_logged_in")
