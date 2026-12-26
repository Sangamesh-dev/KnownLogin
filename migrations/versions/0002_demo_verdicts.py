"""Demo visitors may give verdicts, which are deleted with them. Real ones stay forever."""

from alembic import op

revision = "0002"
down_revision = "0001"
LINKS = {"analyst_id": "users", "attempt_id": "login_attempts", "user_id": "users"}


def link(on_delete: str = "") -> None:
    for column, table in LINKS.items():
        op.execute(f"""ALTER TABLE analyst_log DROP CONSTRAINT analyst_log_{column}_fkey,
                       ADD CONSTRAINT analyst_log_{column}_fkey
                           FOREIGN KEY ({column}) REFERENCES {table} {on_delete}""")


def upgrade() -> None:
    # Invented background logins that every visitor sees and nobody can change.
    op.execute("ALTER TABLE users ADD sample BOOLEAN NOT NULL DEFAULT false, ADD CHECK (demo OR NOT sample)")
    # NULL means never. Everything saved before this migration keeps NULL.
    op.execute("ALTER TABLE analyst_log ADD deletable_at TIMESTAMPTZ")
    op.execute("CREATE INDEX analyst_log_attempt ON analyst_log (attempt_id)")
    link("ON DELETE CASCADE")   # the trigger below still refuses it for real verdicts
    op.execute("""
        CREATE FUNCTION analyst_log_fill() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE analyst users;
        BEGIN
            SELECT * INTO analyst FROM users WHERE id = NEW.analyst_id;
            IF analyst.demo IS DISTINCT FROM (SELECT demo FROM users WHERE id = NEW.user_id) THEN
                RAISE EXCEPTION 'demo and real accounts must not be mixed';
            END IF;
            -- Copied from the account, whatever the app sent, and it cannot change later.
            NEW.deletable_at := analyst.expires_at;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER fill BEFORE INSERT ON analyst_log
                  FOR EACH ROW EXECUTE FUNCTION analyst_log_fill()""")
    op.execute("""
        CREATE OR REPLACE FUNCTION analyst_log_only_grows() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.deletable_at <= now() THEN
                    RETURN OLD;   -- a demo verdict whose visitor has expired
                END IF;
            END IF;
            RAISE EXCEPTION 'the analyst log can only grow';
        END $$""")
    op.execute("""CREATE TRIGGER never_emptied BEFORE TRUNCATE ON analyst_log
                  FOR EACH STATEMENT EXECUTE FUNCTION analyst_log_only_grows()""")


def downgrade() -> None:
    op.execute("DROP TRIGGER never_emptied ON analyst_log")
    op.execute("DROP TRIGGER fill ON analyst_log")
    op.execute("DROP FUNCTION analyst_log_fill")
    op.execute("""
        CREATE OR REPLACE FUNCTION analyst_log_only_grows() RETURNS trigger LANGUAGE plpgsql AS
        $$ BEGIN RAISE EXCEPTION 'the analyst log can only grow'; END $$""")
    link()
    op.execute("DROP INDEX analyst_log_attempt")
    op.execute("ALTER TABLE analyst_log DROP deletable_at")
    op.execute("ALTER TABLE users DROP sample")
