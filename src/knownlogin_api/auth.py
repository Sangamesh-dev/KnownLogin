"""Log in, log out, and the decision for each login."""

import random
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.rows import namedtuple_row
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from knownlogin_api import client, passwords, tokens
from knownlogin_api.context import SESSION_COOKIE, ChangingUser, Context, Ctx, User
from knownlogin_api.scoring import Login, Score, score

CHALLENGE_COOKIE = "__Host-challenge"
SESSION_SECONDS = 30 * 60
CHALLENGE_SECONDS = 5 * 60

router = APIRouter(prefix="/auth")
# Only for normal mode. Demo mode has its own login route, which takes a scenario name.
login_router = APIRouter(prefix="/auth")


def clean_text(text: str) -> str:
    """Refuse what Postgres or UTF-8 cannot hold, instead of failing later."""
    try:
        text.encode()
    except UnicodeEncodeError:
        raise ValueError("not valid text") from None
    if "\x00" in text:
        raise ValueError("not valid text")
    return text


Text = Annotated[str, AfterValidator(clean_text)]


def locked_error() -> HTTPException:
    return HTTPException(403, "Too many wrong codes. New logins are locked for up to 15 minutes.")


class LoginRequest(BaseModel):
    # Forbidding extra fields means a client cannot even try to send an IP, country or device.
    model_config = ConfigDict(extra="forbid")
    name: Annotated[Text, Field(min_length=1, max_length=100)]
    password: Annotated[Text, Field(min_length=1, max_length=200)]


def address(request: Request, ctx: Context) -> str | None:
    # Every line of the header: a client can send its own line before the one the proxy adds.
    return client.client_ip(request.client.host if request.client else "",
                            ",".join(request.headers.getlist("X-Forwarded-For")),
                            ctx.settings.trusted_proxies)


def lock_user(con: psycopg.Connection, user_id: int) -> tuple[Any, datetime] | None:
    """The user, locked until the transaction ends, and the time after getting the lock."""
    user = con.cursor(row_factory=namedtuple_row).execute(
        """SELECT * FROM users WHERE id = %s AND (expires_at IS NULL OR expires_at > now())
           FOR UPDATE""", [user_id]).fetchone()
    # A separate statement: the first one may have waited for another login of this user.
    return (user, con.execute("SELECT clock_timestamp()").fetchone()[0]) if user else None


def save_attempt(con: psycopg.Connection, ctx: Context, user_id: int | None, at: datetime,
                 login: Login, decision: str, outcome: str, scored: Score | None = None,
                 scenario: str | None = None) -> int:
    done = at if outcome == "succeeded" else None
    return con.execute(
        """INSERT INTO login_attempts (user_id, demo, at, ip, country, asn, device, os, browser,
               features, score, reasons, rules_version, no_history, decision, outcome,
               completed_at, trusted_at, failed_at, scenario)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           RETURNING id""",
        [user_id, ctx.settings.demo_mode, at, login.ip, login.country, login.asn, login.device,
         login.os, login.browser, *((Jsonb(scored.features), scored.score, scored.reasons,
                                     ctx.rules.version, bool(scored.features["no_history"]))
                                    if scored else (None, None, [], None, None)),
         decision, outcome, done, done, at if outcome == "wrong_password" else None,
         scenario]).fetchone()[0]


def usual_times(seed: str, until: datetime, every: int, logins: int) -> list[datetime]:
    """About `every` hours apart, but never exactly. The same seed always gives the same gaps."""
    uneven = random.Random(seed)
    return [until - timedelta(hours=n * every, seconds=uneven.randrange(3000)) for n in range(1, logins + 1)]


def add_history(con: psycopg.Connection, user_id: int, usual: Login, until: datetime, every: int,
                logins: int) -> None:
    """Demo mode: usual logins. They have no score."""
    con.execute("""
        INSERT INTO login_attempts (user_id, demo, at, ip, country, asn, device, os, browser,
            decision, outcome, completed_at, trusted_at)
        SELECT %s, true, t, %s, %s, %s, %s, %s, %s, 'allow', 'succeeded', t, t
        FROM unnest(%s::timestamptz[]) AS times(t)""",
        [user_id, usual.ip, usual.country, usual.asn, usual.device, usual.os, usual.browser,
         usual_times(usual.ip, until, every, logins)])


def set_cookie(response: Response, name: str, value: str, seconds: int) -> None:
    response.set_cookie(name, value, max_age=seconds, path="/", secure=True, httponly=True,
                        samesite="strict")


def start_session(ctx: Context, response: Response, user: Any) -> dict:
    """Runs before the commit: if Redis fails, the login is not saved as a success either."""
    csrf = secrets.token_urlsafe(32)
    token = tokens.put(ctx.redis, "session", {
        "user_id": user.id, "version": user.session_version, "csrf": csrf}, SESSION_SECONDS)
    set_cookie(response, SESSION_COOKIE, token, SESSION_SECONDS)
    return {"status": "signed_in", "csrf_token": csrf}


def end_session(ctx: Context, request: Request, response: Response) -> None:
    tokens.drop(ctx.redis, "session", request.cookies[SESSION_COOKIE])
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")


def start_challenge(ctx: Context, response: Response, user: Any, attempt_id: int) -> dict:
    """The ID goes to the page and the secret to a cookie. Both are needed to use a code."""
    secret = secrets.token_urlsafe(32)
    challenge = tokens.put(ctx.redis, "challenge", {
        "user_id": user.id, "version": user.session_version, "attempt_id": attempt_id,
        "browser": tokens.key("browser", secret)}, CHALLENGE_SECONDS)
    set_cookie(response, CHALLENGE_COOKIE, secret, CHALLENGE_SECONDS)
    return {"status": "code_needed", "challenge_id": challenge}


@login_router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, ctx: Ctx) -> dict:
    ip = address(request, ctx)
    seen = Login(ip, *ctx.lookup.find(ip), *client.device(request.headers.get("User-Agent")))
    return sign_in(ctx, response, body, ip, seen)


def sign_in(ctx: Context, response: Response, body: LoginRequest, ip: str | None, seen: Login,
            scenario: str | None = None,
            prepare: Callable[[psycopg.Connection, int, datetime], None] | None = None) -> dict:
    """Check the password, score the login and decide. Demo mode adds a scenario to prepare."""
    name = body.name.strip().lower()
    tokens.limit(ctx.redis, "login-address", str(ip), 20)
    tokens.limit(ctx.redis, "login-name", name, 10)

    with ctx.pool.connection() as con:
        found = con.execute("""SELECT id, password_hash FROM users WHERE name = %s AND demo = %s
                               AND (expires_at IS NULL OR expires_at > now())""",
                            [name, ctx.settings.demo_mode]).fetchone()
    user_id, saved_hash = found or (None, None)
    # No connection is held during this slow check.
    if not passwords.matches(saved_hash, body.password):
        with ctx.pool.connection() as con:
            now = con.execute("SELECT clock_timestamp()").fetchone()[0]
            save_attempt(con, ctx, user_id, now, seen, "reject", "wrong_password", None, scenario)
        raise HTTPException(401, "Wrong name or password.")

    # Everything below is one transaction, and other logins of this user wait for it.
    with ctx.pool.connection() as con:
        locked = lock_user(con, user_id)
        if locked is None:   # deleted in the meantime
            raise HTTPException(401, "Wrong name or password.")
        user, now = locked
        if prepare:
            prepare(con, user_id, now)
        scored = score(con, ctx.rules, user_id, seen, now)
        blocked = user.locked_until is not None and user.locked_until > now
        if scored.features["no_history"]:
            # The clean-up may have emptied the history of an old account. Only a young one can be new here.
            risky = con.execute("SELECT %s < %s - make_interval(days => login_days) FROM limits",
                                [user.created_at, now]).fetchone()[0]
        else:
            risky = scored.score >= ctx.rules.threshold
        if blocked:
            save_attempt(con, ctx, user_id, now, seen, "block", "blocked", scored, scenario)
        elif risky or user.role == "analyst":
            attempt_id = save_attempt(con, ctx, user_id, now, seen, "challenge", "waiting_for_code",
                                      scored, scenario)
            reply = start_challenge(ctx, response, user, attempt_id)
        else:
            attempt_id = save_attempt(con, ctx, user_id, now, seen, "allow", "succeeded", scored, scenario)
            reply = start_session(ctx, response, user)
        if not blocked:   # only the demo tells which saved login this was
            return reply | ({"login_id": attempt_id} if scenario else {})
    raise locked_error()


@router.get("/me")
def me(user: User) -> dict:
    return {"name": user.name, "role": user.role, "csrf_token": user.csrf_token}


@router.post("/logout", status_code=204)
def logout(user: ChangingUser, request: Request, response: Response, ctx: Ctx) -> None:
    end_session(ctx, request, response)
