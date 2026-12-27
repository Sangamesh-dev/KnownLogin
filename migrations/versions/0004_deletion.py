"""Deleting accounts and old data, still without a DELETE right for the app.

The app may only call delete_account() and delete_old_logins(). Their limits are in a table that only the
owner can change: migrations/env.py writes them from the environment at each start.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
FOR_THE_APP = ("delete_account(BIGINT)", "delete_old_logins()")
OWNER_ONLY = ("remove_analyst(TEXT)",)

# A real entry changes in two ways only: it loses a link, or it is older than the limit and goes.
ONLY_GROWS = """
    CREATE OR REPLACE FUNCTION analyst_log_only_grows() RETURNS trigger LANGUAGE plpgsql
    SET search_path = public, pg_temp AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            IF OLD.deletable_at <= now() THEN
                RETURN OLD;   -- a demo verdict whose visitor has expired
            ELSIF OLD.deletable_at IS NULL
                  AND OLD.at < now() - make_interval(days => (SELECT log_days FROM limits)) THEN
                RETURN OLD;
            END IF;
        ELSIF TG_OP = 'UPDATE' THEN
            IF OLD.deletable_at IS NULL
               AND (NEW.id, NEW.at, NEW.action, NEW.old_verdict, NEW.new_verdict, NEW.deletable_at)
                   IS NOT DISTINCT FROM
                   (OLD.id, OLD.at, OLD.action, OLD.old_verdict, OLD.new_verdict, OLD.deletable_at)
               AND (NEW.attempt_id IS NULL OR NEW.attempt_id IS NOT DISTINCT FROM OLD.attempt_id)
               AND (NEW.user_id IS NOT DISTINCT FROM OLD.user_id AND NEW.note = OLD.note
                    OR NEW.user_id IS NULL AND NEW.note = '')
               AND (NEW.analyst_id IS NOT DISTINCT FROM OLD.analyst_id
                        AND NEW.former_analyst IS NOT DISTINCT FROM OLD.former_analyst
                    OR OLD.analyst_id IS NOT NULL AND NEW.analyst_id IS NULL) THEN
                RETURN NEW;
            END IF;
        END IF;
        RAISE EXCEPTION 'the analyst log can only grow';
    END $$"""


def upgrade() -> None:
    op.execute("""
        CREATE TABLE limits (
            one BOOLEAN PRIMARY KEY DEFAULT true CHECK (one),
            login_days INTEGER NOT NULL DEFAULT 90 CHECK (login_days BETWEEN 30 AND 3650),
            log_days INTEGER NOT NULL DEFAULT 365 CHECK (log_days BETWEEN login_days AND 3650),
            deletions_per_hour INTEGER NOT NULL DEFAULT 10 CHECK (deletions_per_hour BETWEEN 1 AND 1000)
        )""")
    op.execute("INSERT INTO limits DEFAULT VALUES")
    op.execute("GRANT SELECT ON limits TO knownlogin_app")
    # Only times, nobody's name. One row, so that two deletions at the same moment must wait for each other.
    op.execute("""CREATE TABLE account_deletions (one BOOLEAN PRIMARY KEY DEFAULT true CHECK (one),
                                                  times TIMESTAMPTZ[] NOT NULL DEFAULT '{}')""")
    op.execute("INSERT INTO account_deletions DEFAULT VALUES")

    # A removed analyst keeps one random ID, the same in all their entries.
    op.execute("""ALTER TABLE analyst_log ALTER analyst_id DROP NOT NULL, ADD former_analyst UUID,
                  ADD CONSTRAINT who_did_it CHECK ((analyst_id IS NULL) = (former_analyst IS NOT NULL))""")
    op.execute(ONLY_GROWS)

    # Not now(): a hacked app could keep an old transaction open, where now() stands still.
    op.execute("""
        CREATE FUNCTION delete_account(who BIGINT) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = public, pg_temp AS $$
        DECLARE lately INTEGER;
        BEGIN
            PERFORM FROM users WHERE id = who AND NOT demo AND role = 'user' FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'only the account of a normal user can be deleted here';
            END IF;
            UPDATE account_deletions SET times = clock_timestamp() || ARRAY(
                SELECT t FROM unnest(times) t WHERE t > clock_timestamp() - interval '1 hour')
            RETURNING cardinality(times) INTO lately;
            IF lately > (SELECT deletions_per_hour FROM limits) THEN
                RAISE EXCEPTION 'too many accounts were deleted in the last hour'
                    USING ERRCODE = 'program_limit_exceeded';
            END IF;
            UPDATE analyst_log SET user_id = NULL, attempt_id = NULL, note = ''
            WHERE user_id = who OR attempt_id IN (SELECT id FROM login_attempts WHERE user_id = who);
            DELETE FROM users WHERE id = who;   -- and their logins with them
        END $$""")
    # The app calls it every minute. In parts, so that a large first clean-up cannot run into a timeout.
    op.execute("""
        CREATE FUNCTION delete_old_logins() RETURNS void LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = public, pg_temp AS $$
        DECLARE old BIGINT[] := ARRAY(
            SELECT id FROM login_attempts
            WHERE NOT demo AND at < now() - make_interval(days => (SELECT login_days FROM limits))
            ORDER BY at LIMIT 10000);
        BEGIN
            DELETE FROM analyst_log WHERE deletable_at IS NULL
                AND at < now() - make_interval(days => (SELECT log_days FROM limits));
            UPDATE analyst_log SET attempt_id = NULL WHERE attempt_id = ANY(old);
            DELETE FROM login_attempts WHERE id = ANY(old);
        END $$""")
    op.execute("""
        CREATE FUNCTION remove_analyst(who TEXT) RETURNS UUID LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        DECLARE
            gone BIGINT;
            alias UUID := gen_random_uuid();
        BEGIN
            SELECT id INTO gone FROM users WHERE name = who AND NOT demo AND role = 'analyst' FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'there is no analyst with this name';
            END IF;
            UPDATE analyst_log SET user_id = NULL, attempt_id = NULL, note = ''
            WHERE user_id = gone OR attempt_id IN (SELECT id FROM login_attempts WHERE user_id = gone);
            UPDATE analyst_log SET analyst_id = NULL, former_analyst = alias WHERE analyst_id = gone;
            DELETE FROM users WHERE id = gone;
            RETURN alias;
        END $$""")
    for function in (*FOR_THE_APP, *OWNER_ONLY):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
    for function in FOR_THE_APP:
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO knownlogin_app")


def downgrade() -> None:
    """Refuses if an analyst was removed, because the old table needs a user for every entry."""
    for function in (*FOR_THE_APP, *OWNER_ONLY):
        op.execute(f"DROP FUNCTION {function}")
    op.execute("""
        CREATE OR REPLACE FUNCTION analyst_log_only_grows() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.deletable_at <= now() THEN
                    RETURN OLD;
                END IF;
            END IF;
            RAISE EXCEPTION 'the analyst log can only grow';
        END $$""")
    op.execute("""ALTER TABLE analyst_log ALTER analyst_id SET NOT NULL, DROP CONSTRAINT who_did_it,
                  DROP former_analyst""")
    op.execute("DROP TABLE account_deletions, limits")
