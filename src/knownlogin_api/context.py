"""What every request needs, made once at startup, and the check of who is signed in."""

import hmac
from dataclasses import dataclass
from typing import Annotated

from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from psycopg.rows import namedtuple_row
from psycopg_pool import ConnectionPool
from redis import Redis

from knownlogin_api import tokens
from knownlogin_api.client import IpLookup
from knownlogin_api.rules import LiveRules
from knownlogin_api.settings import Settings

# The __Host- prefix makes browsers refuse the cookie without Secure or from another subdomain.
SESSION_COOKIE = "__Host-session"


@dataclass(frozen=True)
class Context:
    settings: Settings
    rules: LiveRules
    lookup: IpLookup | None   # None in demo mode, where scenarios set the place
    pool: ConnectionPool
    redis: Redis
    fernet: Fernet


@dataclass(frozen=True)
class SignedIn:
    user_id: int
    name: str
    role: str
    demo: bool
    csrf_token: str


def get_context(request: Request) -> Context:
    return request.app.state.context


Ctx = Annotated[Context, Depends(get_context)]


def signed_in(request: Request, ctx: Ctx) -> SignedIn:
    session = tokens.get(ctx.redis, "session", request.cookies.get(SESSION_COOKIE))
    if session:
        # Role and version come from the database each time, so a change works at once.
        with ctx.pool.connection() as con:
            user = con.cursor(row_factory=namedtuple_row).execute(
                """SELECT name, role, demo FROM users
                   WHERE id = %s AND session_version = %s AND demo = %s
                         AND (expires_at IS NULL OR expires_at > now())""",
                [session["user_id"], session["version"], ctx.settings.demo_mode]).fetchone()
        if user:
            return SignedIn(session["user_id"], user.name, user.role, user.demo, session["csrf"])
    raise HTTPException(401, "Not signed in.")


User = Annotated[SignedIn, Depends(signed_in)]


def may_change(request: Request, user: User) -> SignedIn:
    given = request.headers.get("X-CSRF-Token", "")
    if not hmac.compare_digest(given.encode(), user.csrf_token.encode()):
        raise HTTPException(403, "Missing or wrong X-CSRF-Token.")
    return user


ChangingUser = Annotated[SignedIn, Depends(may_change)]
