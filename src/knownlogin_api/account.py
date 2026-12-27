"""What users can do with their own data. Only in normal mode: demo users are deleted after an hour."""

import json
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from knownlogin_api import passwords, tokens
from knownlogin_api.auth import Text, end_session, lock_user, locked_error
from knownlogin_api.context import ChangingUser, Context, Ctx, SignedIn
from knownlogin_api.mfa import Code, check_code

router = APIRouter(prefix="/account")

DECISIONS = {"reject": "Refused", "allow": "Allowed without a code", "challenge": "A code was needed",
             "block": "Blocked"}
OUTCOMES = {"wrong_password": "The password was wrong", "waiting_for_code": "The code was not entered",
            "succeeded": "Signed in", "blocked": "The account was locked after too many wrong codes"}
VERDICTS = {"real_user": "Real user", "takeover": "Takeover"}
ACTIONS = {"verdict": "An analyst judged a login", "unlock": "An analyst unlocked the account"}
LEFT_OUT = [
    "Your password and your authenticator secret. We only keep the password as a hash and the secret encrypted.",
    "The points of each login, what we measured to get them, and the limit for a code. A thief could use them to avoid the check.",
    "What analysts wrote in their notes, and their names. Notes can contain points or name other people. Ask us, and "
    "a person will check what we can give you.",
]


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: Annotated[Text, Field(min_length=1, max_length=200)]
    code: Code


def prove(con: psycopg.Connection, ctx: Context, me: SignedIn, saved_hash: str, code: str) -> HTTPException | None:
    """Check the code of the signed-in user. The error is returned, so that wrong codes are saved first."""
    locked = lock_user(con, me.user_id)
    if locked is None or locked[0].password_hash != saved_hash:
        return HTTPException(401, "Not signed in.")
    user, now = locked
    if user.locked_until and user.locked_until > now:
        return locked_error()
    checked = check_code(con, ctx, user, now, code)
    return None if checked == "right" else locked_error() if checked == "locked" else wrong_proof()


def wrong_proof() -> HTTPException:
    return HTTPException(400, "Wrong password or code.")


def check_password(ctx: Context, me: SignedIn, password: str) -> str:
    """The saved hash, if the password is right. No connection is held during this slow check."""
    tokens.limit(ctx.redis, "account", str(me.user_id), 10)
    with ctx.pool.connection() as con:
        found = con.execute("SELECT password_hash FROM users WHERE id = %s", [me.user_id]).fetchone()
    if not found or not passwords.matches(found[0], password):
        raise wrong_proof()
    return found[0]


def everything(con: psycopg.Connection, ctx: Context, user_id: int) -> dict[str, Any]:
    cursor = con.cursor(row_factory=dict_row)
    account = cursor.execute("""SELECT name, role, created_at, has_logged_in, locked_until, wrong_code_times
                                FROM users WHERE id = %s""", [user_id]).fetchone()
    logins = cursor.execute(
        """SELECT at, ip, country, asn AS network_number, device, os AS operating_system, browser, decision, reasons,
                  no_history, outcome, completed_at AS signed_in_at, verdict AS judged_as
           FROM login_attempts WHERE user_id = %s ORDER BY at, id""", [user_id]).fetchall()
    actions = cursor.execute(
        """SELECT at, action, old_verdict, new_verdict FROM analyst_log WHERE user_id = %s ORDER BY id""",
        [user_id]).fetchall()
    texts = {rule.code: rule.text for rule in ctx.rules.rules}
    for login in logins:
        login["reasons"] = [texts.get(code, code) for code in login["reasons"]]
        if login.pop("no_history"):
            login["reasons"].append("There were no earlier logins to compare with")
        login["decision"], login["outcome"] = DECISIONS[login["decision"]], OUTCOMES[login["outcome"]]
        login["judged_as"] = VERDICTS.get(login["judged_as"])
    for action in actions:
        action["action"] = ACTIONS[action["action"]]
        action["old_verdict"], action["new_verdict"] = (
            VERDICTS.get(action[name]) for name in ("old_verdict", "new_verdict"))
    return {"account": account, "logins": logins, "actions_of_analysts": actions, "left_out": LEFT_OUT}


@router.post("/download")
def download(body: Proof, me: ChangingUser, ctx: Ctx) -> Response:
    saved_hash = check_password(ctx, me, body.password)
    with ctx.pool.connection() as con:
        problem = prove(con, ctx, me, saved_hash, body.code)
        data = None if problem else everything(con, ctx, me.user_id)
    if problem:
        raise problem
    return Response(json.dumps(data, indent=2, ensure_ascii=False, default=lambda at: at.isoformat()),
                    media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="knownlogin-data.json"'})


@router.post("/delete", status_code=204)
def delete(body: Proof, me: ChangingUser, request: Request, response: Response, ctx: Ctx) -> None:
    if me.role != "user":   # the database refuses it too
        raise HTTPException(409, "Analysts cannot delete their own account.")
    saved_hash = check_password(ctx, me, body.password)
    try:
        with ctx.pool.connection() as con:
            problem = prove(con, ctx, me, saved_hash, body.code)
            if not problem:
                con.execute("SELECT delete_account(%s)", [me.user_id])
    except psycopg.errors.ProgramLimitExceeded:
        raise HTTPException(409, "Too many accounts were deleted in the last hour.") from None
    if problem:
        raise problem
    end_session(ctx, request, response)   # their other sessions no longer find a user


@router.post("/sign-out-everywhere", status_code=204)
def sign_out_everywhere(me: ChangingUser, request: Request, response: Response, ctx: Ctx) -> None:
    """Ends every session and every waiting code of this user."""
    with ctx.pool.connection() as con:
        con.execute("UPDATE users SET session_version = session_version + 1 WHERE id = %s", [me.user_id])
    end_session(ctx, request, response)
