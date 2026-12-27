"""The second step of a risky login: a code from the authenticator app."""

import hmac
from datetime import datetime, timedelta
from typing import Annotated, Any

import psycopg
import pyotp
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from knownlogin_api import tokens
from knownlogin_api.auth import (CHALLENGE_COOKIE, Text, address, lock_user, locked_error,
                                 start_session)
from knownlogin_api.client import limit_key
from knownlogin_api.context import Context, Ctx

MAX_WRONG_CODES = 5
WINDOW = LOCK_TIME = timedelta(minutes=15)
STEP_SECONDS = 30

router = APIRouter(prefix="/auth")


Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class CodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challenge_id: Annotated[Text, Field(min_length=1, max_length=100)]
    code: Code


def matching_step(secret: str, code: str, now: datetime, last_step: int) -> int | None:
    """The 30-second step of this code, one step early or late, but never a used or older one."""
    current = int(now.timestamp()) // STEP_SECONDS
    return next((step for step in (current - 1, current, current + 1) if step > last_step
                 and hmac.compare_digest(pyotp.TOTP(secret).generate_otp(step), code)), None)


def check_code(con: psycopg.Connection, ctx: Context, user: Any, now: datetime, code: str) -> str:
    """'right', 'wrong', or 'locked' if it was one wrong code too many. Each is saved with the transaction."""
    step = matching_step(ctx.fernet.decrypt(user.totp_secret).decode(), code, now, user.totp_last_step)
    if step is not None:
        con.execute("""UPDATE users SET totp_last_step = %s, wrong_code_times = '{}', locked_until = NULL
                       WHERE id = %s""", [step, user.id])
        return "right"
    wrong = [t for t in user.wrong_code_times if t > now - WINDOW] + [now]
    block = len(wrong) >= MAX_WRONG_CODES
    con.execute("UPDATE users SET wrong_code_times = %s, locked_until = %s WHERE id = %s",
                [[] if block else wrong, now + LOCK_TIME if block else None, user.id])
    return "locked" if block else "wrong"


@router.post("/mfa")
def enter_code(body: CodeRequest, request: Request, response: Response, ctx: Ctx) -> dict:
    tokens.limit(ctx.redis, "code-address", limit_key(address(request, ctx)), 20)
    refused = HTTPException(401, "Wrong or expired code. Try again, or log in again.")
    challenge = tokens.get(ctx.redis, "challenge", body.challenge_id)
    cookie = tokens.key("browser", request.cookies.get(CHALLENGE_COOKIE, ""))
    if challenge is None or not hmac.compare_digest(challenge["browser"], cookie):
        raise refused

    # Leaving this block saves it, so errors for the client are raised after it.
    with ctx.pool.connection() as con:
        locked = lock_user(con, challenge["user_id"])
        if locked is None or locked[0].session_version != challenge["version"]:
            raise refused
        user, now = locked
        if user.locked_until and user.locked_until > now:
            raise locked_error()
        waiting = con.execute("SELECT 1 FROM login_attempts WHERE id = %s AND outcome = 'waiting_for_code'",
                              [challenge["attempt_id"]]).fetchone()
        if not waiting:   # already used
            raise refused
        checked = check_code(con, ctx, user, now, body.code)
        if checked == "right":
            con.execute("""UPDATE login_attempts SET outcome = 'succeeded', completed_at = %s, trusted_at = %s
                           WHERE id = %s""", [now, now, challenge["attempt_id"]])
            result = start_session(ctx, response, user)
        elif checked == "locked":
            con.execute("UPDATE login_attempts SET decision = 'block', outcome = 'blocked' WHERE id = %s",
                        [challenge["attempt_id"]])
    if checked != "right":
        raise locked_error() if checked == "locked" else refused
    tokens.drop(ctx.redis, "challenge", body.challenge_id)
    response.delete_cookie(CHALLENGE_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return result
