"""Users, login attempts and the analyst log."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name TEXT NOT NULL UNIQUE CHECK (name = lower(name)),
            password_hash TEXT NOT NULL,
            totp_secret TEXT NOT NULL,                -- encrypted with TOTP_KEY
            totp_last_step BIGINT NOT NULL DEFAULT 0, -- codes up to this step are used up
            role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'analyst')),
            demo BOOLEAN NOT NULL DEFAULT false,
            expires_at TIMESTAMPTZ,
            wrong_codes INTEGER NOT NULL DEFAULT 0,
            wrong_codes_since TIMESTAMPTZ,
            locked_until TIMESTAMPTZ,
            -- Raising this ends every session and pending challenge of the user at once.
            session_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (demo = (expires_at IS NOT NULL))
        )""")
    op.execute("""
        CREATE TABLE login_attempts (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            user_id BIGINT REFERENCES users ON DELETE CASCADE, -- NULL if there is no such user
            demo BOOLEAN NOT NULL,
            at TIMESTAMPTZ NOT NULL,
            ip TEXT, country TEXT, asn BIGINT, device TEXT, os TEXT, browser TEXT,
            features JSONB, score INTEGER, reasons TEXT[] NOT NULL DEFAULT '{}',
            rules_version TEXT, no_history BOOLEAN,
            decision TEXT NOT NULL CHECK (decision IN ('reject', 'allow', 'challenge', 'block')),
            outcome TEXT NOT NULL
                CHECK (outcome IN ('wrong_password', 'waiting_for_code', 'succeeded', 'blocked')),
            completed_at TIMESTAMPTZ, -- when it fully succeeded; never changes
            trusted_at TIMESTAMPTZ,   -- the same time while it counts as history, else NULL
            failed_at TIMESTAMPTZ,    -- set while a wrong password counts as a recent failure
            scenario TEXT,
            verdict TEXT CHECK (verdict IN ('real_user', 'takeover')),
            CHECK (trusted_at IS NULL OR trusted_at IS NOT DISTINCT FROM completed_at),
            CHECK ((completed_at IS NOT NULL) = (outcome = 'succeeded')),
            CHECK (failed_at IS NULL OR outcome = 'wrong_password'),
            CHECK ((decision = 'reject') = (outcome = 'wrong_password'))
        )""")
    op.execute("""CREATE INDEX login_attempts_trusted ON login_attempts (user_id, trusted_at)
                  INCLUDE (ip, country, asn, device, os, browser) WHERE trusted_at IS NOT NULL""")
    op.execute("""CREATE INDEX login_attempts_failed ON login_attempts (user_id, failed_at)
                  WHERE failed_at IS NOT NULL""")
    op.execute("CREATE INDEX login_attempts_newest ON login_attempts (demo, at DESC, id DESC)")
    op.execute("""
        CREATE TABLE analyst_log (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            analyst_id BIGINT NOT NULL REFERENCES users,
            action TEXT NOT NULL CHECK (action IN ('verdict', 'unlock')),
            attempt_id BIGINT REFERENCES login_attempts,
            user_id BIGINT REFERENCES users,
            old_verdict TEXT, new_verdict TEXT,
            note TEXT NOT NULL
        )""")
    op.execute("""
        CREATE FUNCTION analyst_log_only_grows() RETURNS trigger LANGUAGE plpgsql AS
        $$ BEGIN RAISE EXCEPTION 'the analyst log can only grow'; END $$""")
    op.execute("""CREATE TRIGGER only_grows BEFORE UPDATE OR DELETE ON analyst_log
                  FOR EACH ROW EXECUTE FUNCTION analyst_log_only_grows()""")


def downgrade() -> None:
    op.execute("DROP TABLE analyst_log, login_attempts, users")
    op.execute("DROP FUNCTION analyst_log_only_grows")
