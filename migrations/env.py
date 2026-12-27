"""Alembic connects as the database owner, with the PG* environment variables. The app never does."""

import os

import psycopg
from alembic import context
from psycopg import sql
from sqlalchemy import create_engine


def give_app_its_login() -> None:
    """Create the app's own database user, or set its password again. Migrations give it its rights."""
    password = os.environ.get("APP_DB_PASSWORD", "")
    if not password or "change-me" in password:
        raise SystemExit("APP_DB_PASSWORD is not set. Run scripts/setup.ps1 first.")
    with psycopg.connect() as con:
        # Users belong to the whole server, so another database may be doing this right now.
        con.execute("LOCK TABLE pg_authid IN SHARE ROW EXCLUSIVE MODE")
        if not con.execute("SELECT 1 FROM pg_roles WHERE rolname = 'knownlogin_app'").fetchone():
            con.execute("CREATE ROLE knownlogin_app")
        # Hashed here, so the password can never end up in the server's log.
        hashed = con.pgconn.encrypt_password(password.encode(), b"knownlogin_app", b"scram-sha-256")
        con.execute(sql.SQL("""ALTER ROLE knownlogin_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                               NOREPLICATION NOBYPASSRLS PASSWORD {}""").format(hashed.decode()))


give_app_its_login()
engine = create_engine("postgresql+psycopg://", creator=psycopg.connect)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
