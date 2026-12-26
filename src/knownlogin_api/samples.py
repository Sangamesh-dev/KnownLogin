"""Demo mode: invented background logins that every visitor sees and nobody can change.

Only the logins are invented. Their scores come from the real rules, and they are made again every day.
"""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

import psycopg

from knownlogin_api import auth, passwords, users
from knownlogin_api.context import Context
from knownlogin_api.scoring import Login, score

LIFETIME = timedelta(days=1)
CODE_TIME = timedelta(seconds=40)
HISTORY_LOGINS = 24


@dataclass(frozen=True)
class SampleUser:
    usual: Login
    every: int   # hours between two usual logins. 6 or 18 makes each part of the day equally usual
    odd: tuple[tuple[float, dict, str], ...] = ()   # hours ago, what is different, how it ended


# Addresses and networks are reserved for documentation (RFC 5737 and 5398).
ABROAD = {"ip": "203.0.113.77", "country": "ES", "asn": 64505}
NEW_WIFI = {"ip": "198.51.100.61", "asn": 64506}
NEW_PHONE = {"device": "mobile", "os": "Android", "browser": "Chrome Mobile"}
USERS = {
    "sample-ada": SampleUser(Login("192.0.2.21", "NO", 64500, "desktop", "Windows", "Edge"), 6, (
        (5.2, ABROAD, "succeeded"),)),
    "sample-bo": SampleUser(Login("192.0.2.34", "SE", 64501, "mobile", "iOS", "Mobile Safari"), 6, (
        (2.4, NEW_WIFI, "succeeded"), (9.7, {}, "wrong_password"), (9.6, {}, "succeeded"))),
    "sample-chen": SampleUser(Login("192.0.2.47", "NO", 64500, "desktop", "Mac OS X", "Safari"), 18, (
        (7.9, ABROAD | NEW_PHONE, "waiting_for_code"),)),
    "sample-dina": SampleUser(Login("192.0.2.58", "DK", 64502, "desktop", "Windows", "Firefox"), 6, (
        (3.3, NEW_PHONE, "succeeded"), (14.1, {"browser": "Chrome"}, "succeeded"))),
    "sample-emil": SampleUser(Login("192.0.2.63", "NO", 64503, "mobile", "Android", "Chrome Mobile"), 6, (
        *((11 + n / 60, NEW_WIFI, "wrong_password") for n in (9, 7, 6, 4, 2)),
        (11.0, NEW_WIFI, "waiting_for_code"))),
    "sample-fay": SampleUser(Login("192.0.2.70", "FI", 64504, "desktop", "Ubuntu", "Firefox"), 24, (
        (13.0, {}, "succeeded"),)),
}


def logins(user: SampleUser) -> Iterator[tuple[timedelta, Login, str]]:
    """How long ago, what the server saw and how it ended. The oldest first."""
    usual = [(user.every * n + 0.5 + user.every / 10, {}, "succeeded") for n in range(3)]
    for hours, change, end in sorted((*usual, *user.odd), key=lambda one: -one[0]):
        yield timedelta(hours=hours), replace(user.usual, **change), end


def add_one(con: psycopg.Connection, ctx: Context, user_id: int, at: datetime, seen: Login, end: str) -> None:
    if end == "wrong_password":
        auth.save_attempt(con, ctx, user_id, at, seen, "reject", end)
        return
    scored = score(con, ctx.rules, user_id, seen, at)
    if scored.score < ctx.rules.threshold:
        auth.save_attempt(con, ctx, user_id, at, seen, "allow", "succeeded", scored)
        return
    saved = auth.save_attempt(con, ctx, user_id, at, seen, "challenge", "waiting_for_code", scored)
    if end == "succeeded":
        con.execute("""UPDATE login_attempts SET outcome = 'succeeded', completed_at = %s, trusted_at = %s
                       WHERE id = %s""", [at + CODE_TIME, at + CODE_TIME, saved])


def add_if_missing(ctx: Context) -> None:
    with ctx.pool.connection() as con:
        con.execute("SELECT pg_advisory_xact_lock(1)")   # two processes must not both add them
        there, now = con.execute("SELECT count(*), now() FROM users WHERE sample").fetchone()
        if there:
            return
        for name, user in USERS.items():
            # Nobody knows this password, so nobody can log in as a sample user.
            user_id, _ = users.add(con, ctx.fernet, name, passwords.NOBODY, "user", now + LIFETIME)
            con.execute("UPDATE users SET sample = true WHERE id = %s", [user_id])
            auth.add_history(con, user_id, user.usual, now - timedelta(days=3), user.every, HISTORY_LOGINS)
            for ago, seen, end in logins(user):
                add_one(con, ctx, user_id, now - ago, seen, end)
