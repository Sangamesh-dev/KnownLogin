"""Demo mode: temporary users and fixed scenarios. None of this exists when DEMO_MODE is off.

The addresses and networks are reserved for documentation, and the history is invented.
"""

import asyncio
import logging
import secrets
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Literal, NamedTuple

import psycopg
import pyotp
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg_pool import ConnectionPool, PoolTimeout

from knownlogin_api import auth, passwords, samples, tokens, users
from knownlogin_api.context import VISITOR_COOKIE, Context, Ctx, visitor
from knownlogin_api.mfa import STEP_SECONDS
from knownlogin_api.scoring import Login

LIFETIME = timedelta(hours=1)
MAX_VISITORS = 500
HISTORY_LOGINS = 40
HISTORY_EVERY = 6   # hours, so every part of the day is usual

router = APIRouter()
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Scenario:
    description: str
    login: Login
    wrong_passwords: int = 0


USUAL = Login("192.0.2.10", "NO", 64496, "desktop", "Windows", "Chrome")
COPIED = replace(USUAL, ip="198.51.100.20", asn=64497)
SCENARIOS = {
    "usual": Scenario("The usual place and device", USUAL),
    "new_country_known_device": Scenario(
        "Travelling: another country, the usual device",
        replace(USUAL, ip="203.0.113.30", country="BR", asn=64498)),
    "new_device_at_home": Scenario(
        "A new phone on the home network",
        replace(USUAL, device="mobile", os="iOS", browser="Mobile Safari")),
    "copied_device": Scenario(
        "A thief in the same country who copied the device. The rules miss this one", COPIED),
    "password_guessing_then_copied_device": Scenario(
        "The same thief, after guessing the password five times", COPIED, wrong_passwords=5),
}


class Account(NamedTuple):
    name: str
    expires_at: datetime


class DemoLoginRequest(auth.LoginRequest):
    scenario: Literal[tuple(SCENARIOS)]


def set_stage(scenario: Scenario, name: str, con: psycopg.Connection, user_id: int, now: datetime) -> None:
    """Back to the starting history. Older attempts stay visible, but no longer count."""
    con.execute("""UPDATE login_attempts SET trusted_at = NULL, failed_at = NULL
                   WHERE user_id = %s AND scenario IS NOT NULL""", [user_id])
    seen = scenario.login
    con.execute("""
        INSERT INTO login_attempts (user_id, demo, at, ip, country, asn, device, os, browser,
            decision, outcome, failed_at, scenario)
        SELECT %s, true, t, %s, %s, %s, %s, %s, %s, 'reject', 'wrong_password', t, %s
        FROM (SELECT %s::timestamptz - (n * 41 + n * n %% 5 * 7) * interval '1 second' AS t
              FROM generate_series(1, %s) n) times""",
        [user_id, seen.ip, seen.country, seen.asn, seen.device, seen.os, seen.browser, name,
         now, scenario.wrong_passwords])


@router.post("/auth/login")
def login(body: DemoLoginRequest, request: Request, response: Response, ctx: Ctx) -> dict:
    scenario = SCENARIOS[body.scenario]
    return auth.sign_in(ctx, response, body, auth.address(request, ctx), scenario.login,
                        body.scenario, partial(set_stage, scenario, body.scenario))


@router.get("/demo/scenarios")
def scenarios() -> list[dict]:
    return [{"name": name, "description": s.description} for name, s in SCENARIOS.items()]


def about(ctx: Context, me: dict) -> dict:
    """What the page needs to log in as the temporary user. Only this visitor's browser gets it."""
    return {"user": me["account"].name, "password": ctx.fernet.decrypt(me["password"]).decode(),
            "expires_at": me["account"].expires_at, "csrf_token": me["csrf"],
            "usual": asdict(USUAL), "provider": samples.PROVIDERS[USUAL.asn], "earlier_logins": HISTORY_LOGINS, "threshold": ctx.rules.threshold}


@router.get("/demo/visitor")
def same_visitor(request: Request, ctx: Ctx) -> dict | None:
    """After a page reload. Nothing if this browser has no temporary user yet."""
    try:
        return about(ctx, visitor(request, ctx))
    except HTTPException:
        return None


@router.post("/demo/visitor")
def new_visitor(request: Request, response: Response, ctx: Ctx) -> dict:
    tokens.limit(ctx.redis, "visitor-address", str(auth.address(request, ctx)), 10)
    name, password = f"demo-{secrets.token_hex(4)}", secrets.token_urlsafe(12)
    password_hash = passwords.HASHER.hash(password)
    with ctx.pool.connection() as con:
        living, now = con.execute("SELECT count(*), now() FROM users WHERE demo AND NOT sample").fetchone()
        if living >= 2 * MAX_VISITORS:
            raise HTTPException(503, "Too many visitors now. Try again in an hour.")
        user_id, _ = users.add(con, ctx.fernet, name, password_hash, "user", now + LIFETIME)
        # Only the name in the verdict log. Nobody knows its password, so nobody logs in with it.
        analyst_id, _ = users.add(con, ctx.fernet, f"{name}-analyst", passwords.NOBODY, "analyst",
                                  now + LIFETIME)
        auth.add_history(con, user_id, USUAL, now, HISTORY_EVERY, HISTORY_LOGINS)
        seconds = int(LIFETIME.total_seconds())
        me = {"user_id": user_id, "analyst_id": analyst_id, "csrf": secrets.token_urlsafe(32),
              "password": ctx.fernet.encrypt(password.encode()).decode()}
        token = tokens.put(ctx.redis, "visitor", me, seconds)
    auth.set_cookie(response, VISITOR_COOKIE, token, seconds)
    return about(ctx, me | {"account": Account(name, now + LIFETIME)})


@router.get("/demo/codes")
def codes(request: Request, ctx: Ctx) -> dict:
    """The current code of this visitor's own temporary user, in place of a phone."""
    account = visitor(request, ctx)["account"]
    seconds = int(account.now.timestamp())
    step = seconds // STEP_SECONDS
    # Never show a used code, because it would be refused.
    code = None if account.totp_last_step >= step else pyotp.TOTP(
        ctx.fernet.decrypt(account.totp_secret).decode()).generate_otp(step)
    return {"code": code, "next_code_in": STEP_SECONDS - seconds % STEP_SECONDS}


def delete_expired(pool: ConnectionPool) -> None:
    with pool.connection() as con:
        con.execute("DELETE FROM users WHERE expires_at <= now()")   # and their logins with them
        con.execute("""DELETE FROM login_attempts
                       WHERE demo AND user_id IS NULL AND at <= now() - interval '1 hour'""")


def tidy(ctx: Context) -> None:
    delete_expired(ctx.pool)
    if ctx.settings.demo_mode:
        samples.add_if_missing(ctx)


async def keep_tidy(ctx: Context) -> None:
    while True:
        try:
            await asyncio.to_thread(tidy, ctx)
        except (psycopg.Error, PoolTimeout) as error:
            log.warning("could not tidy the demo users: %s", type(error).__name__)
        await asyncio.sleep(60)
