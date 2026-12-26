"""Score one login with the saved rules, from the user's own history in Postgres.

This must equal features.features_sql and rules.score of the offline code exactly.
tests_api/test_scoring.py checks that on random histories.
"""

from dataclasses import asdict, dataclass
from datetime import datetime

import psycopg

from knownlogin_api.rules import LiveRules


@dataclass(frozen=True)
class Login:
    """What the server saw. None means unknown, which never counts as new."""
    ip: str | None
    country: str | None
    asn: int | None
    device: str | None
    os: str | None
    browser: str | None


@dataclass(frozen=True)
class Score:
    features: dict
    score: int
    reasons: list[str]


def share(column: str, value: str) -> str:
    """Share of the earlier logins with a known value that had this same value."""
    return (f"CASE WHEN {value} IS NOT NULL THEN count(*) FILTER (WHERE {column} = {value})::float8"
            f" / nullif(count({column}), 0) END")


HOUR_BLOCK = "extract(hour FROM {} AT TIME ZONE 'UTC')::int / 6"
FEATURES = f"""
    WITH history AS (
        SELECT {share("ip", "%(ip)s::text")} AS ip_share,
               {share("device", "%(device)s::text")} AS device_share,
               {share("os", "%(os)s::text")} AS os_share,
               {share("country", "%(country)s::text")} AS country_share,
               {share("asn", "%(asn)s::bigint")} AS asn_share,
               {share("browser", "%(browser)s::text")} AS browser_share,
               {share("(" + HOUR_BLOCK.format("trusted_at") + ")",
                      "(" + HOUR_BLOCK.format("%(at)s::timestamptz") + ")")} AS hour_share,
               max(trusted_at) AS last_success, count(*) AS prior_successes
        FROM login_attempts WHERE user_id = %(user_id)s AND trusted_at < %(at)s
    ), failures AS (
        SELECT count(*) FILTER (WHERE failed_at >= %(at)s::timestamptz - interval '1 hour') AS fails_1h,
               count(*) AS fails_24h
        FROM login_attempts WHERE user_id = %(user_id)s AND failed_at < %(at)s
             AND failed_at >= %(at)s::timestamptz - interval '24 hours'
    )
    SELECT (ip_share = 0)::int AS new_ip, (device_share = 0)::int AS new_device_type,
           (os_share = 0)::int AS new_os, country_share, asn_share, browser_share, hour_share,
           (extract(epoch FROM %(at)s - last_success) * 1000000)::float8 / 3600000000
               AS hours_since_last_success,
           fails_1h, fails_24h, prior_successes, (prior_successes = 0)::int AS no_history
    FROM history, failures"""


def score(con: psycopg.Connection, rules: LiveRules, user_id: int, login: Login,
          at: datetime) -> Score:
    # The conditions are SQL text from rules.json, whose hash was checked at startup.
    fired = ", ".join(f"({rule.condition}) IS TRUE" for rule in rules.rules)
    cursor = con.execute(f"SELECT *, {fired} FROM ({FEATURES}) AS features",
                         asdict(login) | {"user_id": user_id, "at": at})
    names = [column.name for column in cursor.description][:-len(rules.rules)]
    row = cursor.fetchone()
    hits = [rule for rule, hit in zip(rules.rules, row[len(names):], strict=True) if hit]
    return Score(dict(zip(names, row)), sum(rule.weight for rule in hits), [rule.code for rule in hits])
