"""The API in normal mode for the browser tests: real logins, invented places, and two test-only routes."""

import secrets

import psycopg
import uvicorn
from fastapi import HTTPException
from owner import OWNER, alembic

from knownlogin_api import mfa, users
from knownlogin_api.context import Ctx
from knownlogin_api.main import create_app
from knownlogin_api.settings import Settings


class InventedPlaces:
    """10.x is at home in Norway, 20.x is in Brazil."""

    def find(self, ip):
        return {"10": ("NO", 100), "20": ("BR", 300)}.get((ip or "").split(".")[0], (None, None))

    def provider(self, ip, asn):
        return {100: "Home Net", 300: "<b>Abroad</b> Net"}.get(asn)


def main() -> None:
    alembic("upgrade", "head")
    app = create_app(Settings.from_env(), InventedPlaces())
    password = secrets.token_urlsafe(16)
    password_hash = users.HASHER.hash(password)

    @app.get("/test/new/{role}")
    def new_user(role: str, ctx: Ctx) -> dict:
        name = f"{role}-{secrets.token_hex(4)}"
        with psycopg.connect(**OWNER) as con:   # the app may add demo users only
            users.add(con, ctx.fernet, name, password_hash, role)
        return {"name": name, "password": password}

    @app.get("/test/code/{name}")
    def next_code(name: str, ctx: Ctx) -> dict:
        """The code of now, or the next one if that was used. Both are accepted."""
        with ctx.pool.connection() as con:
            secret, used, now = con.execute(
                "SELECT totp_secret, totp_last_step, extract(epoch FROM now())::bigint FROM users WHERE name = %s",
                [name]).fetchone()
        step = max(now // mfa.STEP_SECONDS, used + 1)
        if step > now // mfa.STEP_SECONDS + 1:
            raise HTTPException(409, "Two codes were used already. Wait 30 seconds.")
        return {"code": mfa.pyotp.TOTP(ctx.fernet.decrypt(secret).decode()).generate_otp(step)}

    uvicorn.run(app, host="127.0.0.1", port=8001, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    with psycopg.connect(**OWNER, dbname="postgres", autocommit=True) as connection:
        if not connection.execute("SELECT 1 FROM pg_database WHERE datname = 'web_normal'").fetchone():
            connection.execute("CREATE DATABASE web_normal")
    main()
