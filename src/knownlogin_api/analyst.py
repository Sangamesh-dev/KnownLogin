"""What an analyst sees and may change. The role is checked on the server for every request."""

from pathlib import Path
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi import Path as InPath
from psycopg.rows import dict_row
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from knownlogin_api import samples
from knownlogin_api.auth import CHALLENGE_SECONDS, Text, clean_text, lock_user
from knownlogin_api.context import Context, Ctx, SignedIn, analyst, check_csrf

RESULTS = {"week3": Path("reports/week3_results.json"), "cutoffs": Path("reports/cutoffs.json")}
# The table keeps "waiting_for_code" for good. The code itself ends: after some minutes, when the
# account is locked, or when a takeover verdict signs the user out.
OUTCOME = f"""CASE WHEN a.outcome = 'waiting_for_code' AND (
                      a.at <= now() - interval '{CHALLENGE_SECONDS} seconds' OR u.locked_until > now()
                      OR EXISTS (SELECT FROM analyst_log l WHERE l.user_id = a.user_id
                                 AND l.new_verdict = 'takeover' AND l.at > a.at))
                  THEN 'code_expired' ELSE a.outcome END"""
COLUMNS = f"""a.id, a.at, a.user_id, u.name AS "user", a.ip, a.country, a.asn, a.device, a.os, a.browser,
             a.score, a.reasons, a.decision, {OUTCOME} AS outcome, a.no_history, a.verdict, a.scenario,
             coalesce(u.sample, false) AS sample"""
TABLE = "login_attempts a LEFT JOIN users u ON u.id = a.user_id"
PART_OF_DAY = """(ARRAY['00:00-06:00', '06:00-12:00', '12:00-18:00', '18:00-24:00'])
                 [extract(hour FROM {} AT TIME ZONE 'UTC')::int / 6 + 1]"""


def visible(user: SignedIn) -> str:
    """Part of every query. A demo visitor sees their own account and the samples, nobody else's."""
    return "a.demo AND (a.user_id = %(own_user)s OR u.sample)" if user.demo else "NOT a.demo"


Analyst = Annotated[SignedIn, Depends(analyst)]


def deciding_analyst(request: Request, user: Analyst) -> SignedIn:
    return check_csrf(request, user)


DecidingAnalyst = Annotated[SignedIn, Depends(deciding_analyst)]
Id = Annotated[int, InPath(ge=1, le=2**63 - 1)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
                 AfterValidator(clean_text)]

router = APIRouter(prefix="/analyst")


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user: Text | None = None
    decision: Literal["reject", "allow", "challenge", "block"] | None = None
    outcome: Literal["wrong_password", "waiting_for_code", "code_expired", "succeeded",
                     "blocked"] | None = None
    verdict: Literal["real_user", "takeover", "none"] | None = None
    reason: Annotated[str, Field(pattern="^[A-Z_]{1,50}$")] | None = None
    min_score: Annotated[int, Field(ge=0, le=1000)] | None = None
    no_history: bool | None = None
    starting: bool | None = None
    since: AwareDatetime | None = None
    until: AwareDatetime | None = None
    before: Annotated[int, Field(ge=1, le=2**63 - 1)] | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 50


FILTERS = {
    "user": "u.name = lower(%(user)s)",
    "decision": "a.decision = %(decision)s",
    "outcome": f"{OUTCOME} = %(outcome)s",
    "verdict": "coalesce(a.verdict, 'none') = %(verdict)s",
    "reason": "%(reason)s = ANY(a.reasons)",
    "min_score": "a.score >= %(min_score)s",
    "no_history": "a.no_history = %(no_history)s",
    # The invented logins a demo account starts with. They were never scored.
    "starting": "(a.outcome = 'succeeded' AND a.features IS NULL) = %(starting)s",
    "since": "a.at >= %(since)s",
    "until": "a.at < %(until)s",
    # Continue after the last row of the previous page, so new logins do not shift the pages.
    "before": f"(a.at, a.id) < (SELECT a.at, a.id FROM {TABLE} WHERE a.id = %(before)s AND {{visible}})",
}


@router.get("/logins")
def logins(filters: Annotated[Filters, Query()], user: Analyst, ctx: Ctx) -> dict:
    """Newest first. For the next page, send next_before as before."""
    values = filters.model_dump(exclude_none=True) | {"own_user": user.own_user}
    where = " AND ".join([visible(user), *(sql.format(visible=visible(user))
                                               for name, sql in FILTERS.items() if name in values)])
    with ctx.pool.connection() as con:
        rows = con.cursor(row_factory=dict_row).execute(
            f"SELECT {COLUMNS} FROM {TABLE} WHERE {where} ORDER BY a.at DESC, a.id DESC LIMIT %(limit)s + 1",
            values).fetchall()
    page = rows[:filters.limit]
    return {"logins": page, "next_before": page[-1]["id"] if len(rows) > filters.limit else None}


def compare(con: psycopg.Connection, login: dict) -> dict:
    """This login beside the user's most common values, from logins trusted before it."""
    result = {}
    for name in ("ip", "country", "asn", "device", "os", "browser", "part_of_day_utc"):
        usual = PART_OF_DAY.format("trusted_at") if name == "part_of_day_utc" else name
        most = 4 if name == "part_of_day_utc" else 3
        rows = con.execute(f"""
            SELECT {usual}, count(*) / sum(count(*)) OVER () FROM login_attempts
            WHERE user_id = %s AND trusted_at < %s AND {usual} IS NOT NULL
            GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT {most}""", [login["user_id"], login["at"]]).fetchall()
        result[name] = {"this_login": login[name],
                        "usual": [{"value": value, "share": round(float(share), 3)} for value, share in rows]}
    return result


def providers(con: psycopg.Connection, ctx: Context, login: dict, usual: list[dict]) -> dict[int, str]:
    """Names of the internet providers in the comparison, where we know them."""
    addresses = {login["asn"]: login["ip"]}
    for asn in {one["value"] for one in usual} - {login["asn"]}:
        addresses[asn] = con.execute("""SELECT ip FROM login_attempts WHERE user_id = %s AND asn = %s
                                        AND trusted_at < %s ORDER BY trusted_at DESC LIMIT 1""",
                                     [login["user_id"], asn, login["at"]]).fetchone()[0]
    find = (lambda ip, asn: samples.PROVIDERS.get(asn)) if ctx.settings.demo_mode else ctx.lookup.provider
    return {asn: name for asn, ip in addresses.items() if asn is not None and (name := find(ip, asn))}


@router.get("/logins/{login_id}")
def incident(login_id: Id, user: Analyst, ctx: Ctx) -> dict:
    with ctx.pool.connection() as con:
        cursor = con.cursor(row_factory=dict_row)
        login = cursor.execute(
            f"""SELECT {COLUMNS}, a.features, a.rules_version, a.completed_at, a.trusted_at, u.role,
                       CASE WHEN u.locked_until > now() THEN u.locked_until END AS locked_until,
                       {PART_OF_DAY.format("a.at")} AS part_of_day_utc
                FROM {TABLE} WHERE a.id = %(id)s AND {visible(user)}""",
            {"id": login_id, "own_user": user.own_user}).fetchone()
        if login is None:
            raise HTTPException(404, "No such login.")
        compared = compare(con, login)
        names = providers(con, ctx, login, compared["asn"]["usual"])
        earlier = cursor.execute(
            """SELECT count(*) AS earlier_logins, max(trusted_at) AS last_usual_login FROM login_attempts
               WHERE user_id = %s AND trusted_at < %s""", [login["user_id"], login["at"]]).fetchone()
        # Wrong passwords since the last time the right one was entered, whatever happened next.
        tries = cursor.execute(
            """SELECT count(*), min(at) AS first, max(at) AS last FROM login_attempts
               WHERE user_id = %(user)s AND outcome = 'wrong_password' AND id < %(id)s AND id > (
                   SELECT coalesce(max(id), 0) FROM login_attempts
                   WHERE user_id = %(user)s AND outcome <> 'wrong_password' AND id < %(id)s)""",
            {"user": login["user_id"], "id": login_id}).fetchone()
        log = cursor.execute(
            """SELECT l.at, coalesce(who.name, 'Removed analyst ' || left(l.former_analyst::text, 8)) AS analyst,
                      l.action, l.old_verdict, l.new_verdict, l.note
               FROM analyst_log l LEFT JOIN users who ON who.id = l.analyst_id
               WHERE l.attempt_id = %s OR (l.action = 'unlock' AND l.user_id = %s) ORDER BY l.id""",
            [login_id, login["user_id"]]).fetchall()
    # shortcut: explains old logins with the current rules, fine until a second rules version exists.
    rules = {rule.code: rule for rule in ctx.rules.rules}
    login["reasons"] = [{"code": code, "points": rules[code].weight, "text": rules[code].text}
                        for code in login["reasons"]]
    return login | earlier | {"threshold": ctx.rules.threshold, "compared": compared, "providers": names, "log": log,
                              "wrong_passwords_before": tries, "read_only": read_only(user, login),
                              "own": login["user_id"] == user.user_id}


def read_only(user: SignedIn, login: dict) -> bool:
    """Samples and the starting history have no scenario. A visitor may judge everything else they see."""
    return user.demo and login["scenario"] is None


def not_their_own(user: SignedIn, account: int | None) -> None:
    """Nobody checks themselves. It also stops a thief with an analyst's session from unlocking that account."""
    if account == user.user_id:
        raise HTTPException(403, "Another analyst has to do this for your own account.")


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["real_user", "takeover"]
    note: Note


@router.post("/logins/{login_id}/verdict")
def decide(login_id: Id, body: Verdict, user: DecidingAnalyst, ctx: Ctx) -> dict:
    """A takeover leaves the trusted history and ends the user's sessions and pending challenges."""
    with ctx.pool.connection() as con:
        login = con.cursor(row_factory=dict_row).execute(
            f"SELECT a.user_id, a.scenario FROM {TABLE} WHERE a.id = %(id)s AND {visible(user)}",
            {"id": login_id, "own_user": user.own_user}).fetchone()
        if login is None:
            raise HTTPException(404, "No such login.")
        if read_only(user, login):
            raise HTTPException(403, "Sample data and the starting logins are read-only.")
        account = login["user_id"]
        not_their_own(user, account)
        # The same lock as a login takes, so no login is scored or finished half way through this.
        if account is None or lock_user(con, account) is None:
            raise HTTPException(409, "This login belongs to no account.")
        takeover = body.verdict == "takeover"
        old = con.execute("SELECT verdict FROM login_attempts WHERE id = %s", [login_id]).fetchone()[0]
        con.execute("""UPDATE login_attempts SET verdict = %s, trusted_at = CASE WHEN %s THEN NULL
                       ELSE completed_at END WHERE id = %s""", [body.verdict, takeover, login_id])
        if takeover:
            con.execute("UPDATE users SET session_version = session_version + 1 WHERE id = %s", [account])
        con.execute("""INSERT INTO analyst_log (analyst_id, action, attempt_id, user_id, old_verdict,
                       new_verdict, note) VALUES (%s, 'verdict', %s, %s, %s, %s, %s)""",
                    [user.user_id, login_id, account, old, body.verdict, body.note])
    return {"verdict": body.verdict}


class Unlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: Note


@router.post("/users/{user_id}/unlock")
def unlock(user_id: Id, body: Unlock, user: DecidingAnalyst, ctx: Ctx) -> dict:
    not_their_own(user, user_id)
    with ctx.pool.connection() as con:
        locked = lock_user(con, user_id)
        if locked is None or locked[0].demo or user.demo:
            raise HTTPException(404, "No such user.")
        target, now = locked
        if target.locked_until is None or target.locked_until <= now:
            raise HTTPException(409, "This account is not locked.")
        con.execute("UPDATE users SET locked_until = NULL, wrong_code_times = '{}' WHERE id = %s", [user_id])
        con.execute("INSERT INTO analyst_log (analyst_id, action, user_id, note) VALUES (%s, 'unlock', %s, %s)",
                    [user.user_id, user_id, body.note])
    return {"unlocked": target.name}


@router.get("/results/{name}")
def results(name: Literal["week3", "cutoffs"], request: Request, ctx: Ctx) -> Response:
    if not ctx.settings.demo_mode:   # in the demo anyone may read them: they hold only totals
        analyst(request, ctx)
    return Response(RESULTS[name].read_bytes(), media_type="application/json")
