"""Demo mode: temporary users and fixed scenarios. None of this exists when DEMO_MODE is off.

The addresses and networks are reserved for documentation, and the history is invented.
"""

import asyncio
import logging
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Literal

import psycopg
import pyotp
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg_pool import ConnectionPool, PoolTimeout

from knownlogin_api import auth, passwords, tokens, users
from knownlogin_api.context import Context, Ctx
from knownlogin_api.mfa import STEP_SECONDS
from knownlogin_api.scoring import Login

VISITOR_COOKIE = "__Host-visitor"
LIFETIME = timedelta(hours=1)
MAX_VISITORS = 500
HISTORY_LOGINS = 40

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


class DemoLoginRequest(auth.LoginRequest):
    scenario: Literal[tuple(SCENARIOS)]


def add_history(con: psycopg.Connection, user_id: int, now: datetime) -> None:
    """Every 6 hours, so each part of the day is equally usual."""
    con.execute("""
        INSERT INTO login_attempts (user_id, demo, at, ip, country, asn, device, os, browser,
            decision, outcome, completed_at, trusted_at)
        SELECT %s, true, t, %s, %s, %s, %s, %s, %s, 'allow', 'succeeded', t, t
        FROM (SELECT %s::timestamptz - n * interval '6 hours' AS t FROM generate_series(1, %s) n) times""",
        [user_id, USUAL.ip, USUAL.country, USUAL.asn, USUAL.device, USUAL.os, USUAL.browser,
         now, HISTORY_LOGINS])


def set_stage(scenario: Scenario, name: str, con: psycopg.Connection, user_id: int, now: datetime) -> None:
    """Back to the starting history. Older attempts stay visible, but no longer count."""
    con.execute("""UPDATE login_attempts SET trusted_at = NULL, failed_at = NULL
                   WHERE user_id = %s AND scenario IS NOT NULL""", [user_id])
    seen = scenario.login
    con.execute("""
        INSERT INTO login_attempts (user_id, demo, at, ip, country, asn, device, os, browser,
            decision, outcome, failed_at, scenario)
        SELECT %s, true, t, %s, %s, %s, %s, %s, %s, 'reject', 'wrong_password', t, %s
        FROM (SELECT %s::timestamptz - n * interval '1 minute' AS t FROM generate_series(1, %s) n) times""",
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


@router.post("/demo/visitor")
def new_visitor(request: Request, response: Response, ctx: Ctx) -> dict:
    tokens.limit(ctx.redis, "visitor-address", str(auth.address(request, ctx)), 10)
    name, password = f"demo-{secrets.token_hex(4)}", secrets.token_urlsafe(12)
    names = {"user": name, "analyst": f"{name}-analyst"}
    password_hash = passwords.HASHER.hash(password)
    with ctx.pool.connection() as con:
        living, now = con.execute("SELECT count(*), now() FROM users WHERE demo").fetchone()
        if living >= 2 * MAX_VISITORS:
            raise HTTPException(503, "Too many visitors now. Try again in an hour.")
        for role, user in names.items():
            user_id, _ = users.add(con, ctx.fernet, user, password_hash, role, now + LIFETIME)
            if role == "user":
                add_history(con, user_id, now)
        seconds = int(LIFETIME.total_seconds())
        visitor = tokens.put(ctx.redis, "visitor", {"names": list(names.values())}, seconds)
    auth.set_cookie(response, VISITOR_COOKIE, visitor, seconds)
    return names | {"password": password, "expires_at": now + LIFETIME}


@router.get("/demo/codes")
def codes(request: Request, ctx: Ctx) -> dict:
    """The current codes of this visitor's own two temporary users, in place of a phone."""
    visitor = tokens.get(ctx.redis, "visitor", request.cookies.get(VISITOR_COOKIE))
    found = []
    if visitor:
        with ctx.pool.connection() as con:
            found = con.execute(
                """SELECT name, totp_secret, totp_last_step, extract(epoch FROM now())::float8 FROM users
                   WHERE name = ANY(%s) AND demo AND expires_at > now() ORDER BY id""",
                [visitor["names"]]).fetchall()
    if not found:
        raise HTTPException(401, "Not a demo visitor.")
    seconds = found[0][3]
    step = int(seconds) // STEP_SECONDS
    return {"next_code_in": STEP_SECONDS - int(seconds) % STEP_SECONDS, "codes": [
        {"name": name, "code": None if last >= step else
         pyotp.TOTP(ctx.fernet.decrypt(secret).decode()).generate_otp(step)}
        for name, secret, last, _ in found]}


def delete_expired(pool: ConnectionPool) -> None:
    with pool.connection() as con:
        con.execute("DELETE FROM users WHERE expires_at <= now()")   # and their logins with them
        con.execute("""DELETE FROM login_attempts
                       WHERE demo AND user_id IS NULL AND at <= now() - interval '1 hour'""")


async def keep_deleting_expired(ctx: Context) -> None:
    while True:
        try:
            await asyncio.to_thread(delete_expired, ctx.pool)
        except (psycopg.Error, PoolTimeout) as error:
            log.warning("could not delete expired demo users: %s", type(error).__name__)
        await asyncio.sleep(60)
