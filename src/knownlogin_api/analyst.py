"""What an analyst sees and may change. The role is checked on the server for every request."""

from pathlib import Path
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi import Path as InPath
from psycopg.rows import dict_row
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from knownlogin_api.auth import Text, clean_text, lock_user
from knownlogin_api.context import ChangingUser, Ctx, SignedIn, User

WEEK3 = Path("reports/week3_results.json")
COLUMNS = """a.id, a.at, a.user_id, u.name AS "user", a.ip, a.country, a.asn, a.device, a.os, a.browser,
             a.score, a.reasons, a.decision, a.outcome, a.no_history, a.verdict, a.scenario"""
TABLE = "login_attempts a LEFT JOIN users u ON u.id = a.user_id"
PART_OF_DAY = """(ARRAY['00:00-06:00', '06:00-12:00', '12:00-18:00', '18:00-24:00'])
                 [extract(hour FROM {} AT TIME ZONE 'UTC')::int / 6 + 1]"""


def analyst(user: User) -> SignedIn:
    if user.role != "analyst":
        raise HTTPException(403, "Only for analysts.")
    return user


def deciding_analyst(user: ChangingUser) -> SignedIn:
    if analyst(user).demo:
        raise HTTPException(403, "The demo analyst can only read.")
    return user


Analyst = Annotated[SignedIn, Depends(analyst)]
DecidingAnalyst = Annotated[SignedIn, Depends(deciding_analyst)]
Id = Annotated[int, InPath(ge=1, le=2**63 - 1)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
                 AfterValidator(clean_text)]

router = APIRouter(prefix="/analyst")


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user: Text | None = None
    decision: Literal["reject", "allow", "challenge", "block"] | None = None
    outcome: Literal["wrong_password", "waiting_for_code", "succeeded", "blocked"] | None = None
    verdict: Literal["real_user", "takeover", "none"] | None = None
    reason: Annotated[str, Field(pattern="^[A-Z_]{1,50}$")] | None = None
    min_score: Annotated[int, Field(ge=0, le=1000)] | None = None
    no_history: bool | None = None
    since: AwareDatetime | None = None
    until: AwareDatetime | None = None
    before: Annotated[int, Field(ge=1, le=2**63 - 1)] | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 50


FILTERS = {
    "user": "u.name = lower(%(user)s)",
    "decision": "a.decision = %(decision)s",
    "outcome": "a.outcome = %(outcome)s",
    "verdict": "coalesce(a.verdict, 'none') = %(verdict)s",
    "reason": "%(reason)s = ANY(a.reasons)",
    "min_score": "a.score >= %(min_score)s",
    "no_history": "a.no_history = %(no_history)s",
    "since": "a.at >= %(since)s",
    "until": "a.at < %(until)s",
    # Continue after the last row of the previous page, so new logins do not shift the pages.
    "before": "(a.at, a.id) < (SELECT at, id FROM login_attempts WHERE id = %(before)s)",
}


@router.get("/logins")
def logins(filters: Annotated[Filters, Query()], user: Analyst, ctx: Ctx) -> dict:
    """Newest first. For the next page, send next_before as before."""
    values = filters.model_dump(exclude_none=True) | {"demo": user.demo}
    where = " AND ".join(["a.demo = %(demo)s", *(sql for name, sql in FILTERS.items() if name in values)])
    with ctx.pool.connection() as con:
        rows = con.cursor(row_factory=dict_row).execute(
            f"SELECT {COLUMNS} FROM {TABLE} WHERE {where} ORDER BY a.at DESC, a.id DESC LIMIT %(limit)s + 1",
            values).fetchall()
    page = rows[:filters.limit]
    return {"logins": page, "next_before": page[-1]["id"] if len(rows) > filters.limit else None}


def compare(con: psycopg.Connection, login: dict) -> dict:
    """This login beside the user's three most common values, from logins trusted before it."""
    result = {}
    for name in ("ip", "country", "asn", "device", "os", "browser", "part_of_day_utc"):
        usual = PART_OF_DAY.format("trusted_at") if name == "part_of_day_utc" else name
        rows = con.execute(f"""
            SELECT {usual}, count(*) / sum(count(*)) OVER () FROM login_attempts
            WHERE user_id = %s AND trusted_at < %s AND {usual} IS NOT NULL
            GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3""", [login["user_id"], login["at"]]).fetchall()
        result[name] = {"this_login": login[name],
                        "usual": [{"value": value, "share": round(float(share), 3)} for value, share in rows]}
    return result


@router.get("/logins/{login_id}")
def incident(login_id: Id, user: Analyst, ctx: Ctx) -> dict:
    with ctx.pool.connection() as con:
        cursor = con.cursor(row_factory=dict_row)
        login = cursor.execute(
            f"""SELECT {COLUMNS}, a.features, a.rules_version, a.completed_at, a.trusted_at,
                       CASE WHEN u.locked_until > now() THEN u.locked_until END AS locked_until,
                       {PART_OF_DAY.format("a.at")} AS part_of_day_utc
                FROM {TABLE} WHERE a.id = %s AND a.demo = %s""", [login_id, user.demo]).fetchone()
        if login is None:
            raise HTTPException(404, "No such login.")
        compared = compare(con, login)
        earlier = con.execute("SELECT count(*) FROM login_attempts WHERE user_id = %s AND trusted_at < %s",
                              [login["user_id"], login["at"]]).fetchone()[0]
        log = cursor.execute(
            """SELECT l.at, who.name AS analyst, l.action, l.old_verdict, l.new_verdict, l.note
               FROM analyst_log l JOIN users who ON who.id = l.analyst_id
               WHERE l.attempt_id = %s OR (l.action = 'unlock' AND l.user_id = %s) ORDER BY l.id""",
            [login_id, login["user_id"]]).fetchall()
    # shortcut: explains old logins with the current rules, fine until a second rules version exists.
    rules = {rule.code: rule for rule in ctx.rules.rules}
    login["reasons"] = [{"code": code, "points": rules[code].weight, "text": rules[code].text}
                        for code in login["reasons"]]
    return login | {"threshold": ctx.rules.threshold, "earlier_logins": earlier, "compared": compared,
                    "log": log}


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["real_user", "takeover"]
    note: Note


@router.post("/logins/{login_id}/verdict")
def decide(login_id: Id, body: Verdict, user: DecidingAnalyst, ctx: Ctx) -> dict:
    """A takeover leaves the trusted history and ends the user's sessions and pending challenges."""
    with ctx.pool.connection() as con:
        login = con.execute("SELECT user_id FROM login_attempts WHERE id = %s AND NOT demo",
                            [login_id]).fetchone()
        if login is None:
            raise HTTPException(404, "No such login.")
        # The same lock as a login takes, so no login is scored or finished half way through this.
        if login[0] is None or lock_user(con, login[0]) is None:
            raise HTTPException(409, "This login belongs to no account.")
        takeover = body.verdict == "takeover"
        old = con.execute("SELECT verdict FROM login_attempts WHERE id = %s", [login_id]).fetchone()[0]
        con.execute("""UPDATE login_attempts SET verdict = %s, trusted_at = CASE WHEN %s THEN NULL
                       ELSE completed_at END WHERE id = %s""", [body.verdict, takeover, login_id])
        if takeover:
            con.execute("UPDATE users SET session_version = session_version + 1 WHERE id = %s", [login[0]])
        con.execute("""INSERT INTO analyst_log (analyst_id, action, attempt_id, user_id, old_verdict,
                       new_verdict, note) VALUES (%s, 'verdict', %s, %s, %s, %s, %s)""",
                    [user.user_id, login_id, login[0], old, body.verdict, body.note])
    return {"verdict": body.verdict}


class Unlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: Note


@router.post("/users/{user_id}/unlock")
def unlock(user_id: Id, body: Unlock, user: DecidingAnalyst, ctx: Ctx) -> dict:
    with ctx.pool.connection() as con:
        locked = lock_user(con, user_id)
        if locked is None or locked[0].demo:
            raise HTTPException(404, "No such user.")
        target, now = locked
        if target.locked_until is None or target.locked_until <= now:
            raise HTTPException(409, "This account is not locked.")
        con.execute("UPDATE users SET locked_until = NULL, wrong_code_times = '{}' WHERE id = %s", [user_id])
        con.execute("INSERT INTO analyst_log (analyst_id, action, user_id, note) VALUES (%s, 'unlock', %s, %s)",
                    [user.user_id, user_id, body.note])
    return {"unlocked": target.name}


@router.get("/results/week3")
def week3(user: Analyst) -> Response:
    return Response(WEEK3.read_bytes(), media_type="application/json")
