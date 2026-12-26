"""Build 12 features for each successful login before the test period.

    python -m knownlogin.features            full data
    python -m knownlogin.features --sample   the 1% user sample

A row sees only logins strictly earlier than itself, and what is "known" comes from
earlier successful logins only. This module reads events.parquet, which has no labels.
"""

import argparse
import shutil
from pathlib import Path

import duckdb

from knownlogin.audit import PROCESSED, connect
from knownlogin.split import load_split, period_sql

FEATURE_COLUMNS = [
    "new_ip", "new_device_type", "new_os", "country_share", "asn_share", "browser_share",
    "hour_share", "hours_since_last_success", "fails_1h", "fails_24h", "prior_successes",
    "no_history",
]
GROUPS = 16

# Strictly earlier rows of the same user. Timestamps are stored in microseconds.
EARLIER = "ORDER BY ts RANGE BETWEEN UNBOUNDED PRECEDING AND INTERVAL 1 MICROSECOND PRECEDING"


def known_sql(column: str) -> str:
    """The value, or NULL if it is empty or a placeholder for unknown."""
    text = f"trim({column}::VARCHAR)"
    return (f"CASE WHEN lower({text}) IN ('', '-', 'other') OR lower({text}) LIKE 'unknown%' "
            f"THEN NULL ELSE {text} END")


def family_sql(column: str) -> str:
    """'Chrome Mobile 46.0.2490' becomes 'Chrome Mobile', so updates do not look new.

    If the device type is empty the user agent could not be parsed, so this is unknown too.
    """
    name = known_sql(rf"regexp_replace(trim({column}), '\s+\d.*$', '')")
    return f"CASE WHEN trim(device) <> '' THEN {name} END"


def share_sql(column: str) -> str:
    """Share of the user's earlier successes with a known value that had this same value."""
    same = f"count(*) OVER (PARTITION BY user_id, {column} {EARLIER})"
    total = f"count({column}) OVER (PARTITION BY user_id {EARLIER})"
    return f"CASE WHEN {column} IS NOT NULL AND {total} > 0 THEN {same} / {total} END"


def features_sql(events: Path, group: int, cutoffs: dict) -> str:
    return f"""
        WITH logins AS (
            SELECT row_id, user_id, ts, success, hour(ts) // 6 AS hour_block,
                   {known_sql("ip")} AS ip, {known_sql("country")} AS country,
                   {known_sql("asn")} AS asn, {known_sql("device")} AS device,
                   {family_sql("os")} AS os, {family_sql("browser")} AS browser
            FROM '{events.as_posix()}'
            WHERE ts < TIMESTAMP '{cutoffs["test_start"]}' AND hash(user_id) % {GROUPS} = {group}
        ), good AS (
            FROM logins WHERE success
        ), fails AS (
            -- A join, not a window: one account has millions of failures and 4 successes.
            SELECT good.row_id, count(*) AS fails_24h,
                   count(*) FILTER (bad.ts >= good.ts - INTERVAL 1 HOUR) AS fails_1h
            FROM good JOIN logins AS bad ON bad.user_id = good.user_id AND NOT bad.success
                 AND bad.ts < good.ts AND bad.ts >= good.ts - INTERVAL 24 HOURS
            GROUP BY good.row_id
        ), history AS (
            SELECT row_id, ts,
                   {share_sql("ip")} AS ip_share,
                   {share_sql("device")} AS device_share,
                   {share_sql("os")} AS os_share,
                   {share_sql("country")} AS country_share,
                   {share_sql("asn")} AS asn_share,
                   {share_sql("browser")} AS browser_share,
                   {share_sql("hour_block")} AS hour_share,
                   max(ts) OVER (PARTITION BY user_id {EARLIER}) AS last_success,
                   count(*) OVER (PARTITION BY user_id {EARLIER}) AS prior_successes
            FROM good
        )
        SELECT row_id, {period_sql(cutoffs, "ts")} AS period,
               (ip_share = 0)::INTEGER AS new_ip,
               (device_share = 0)::INTEGER AS new_device_type,
               (os_share = 0)::INTEGER AS new_os,
               country_share, asn_share, browser_share, hour_share,
               date_diff('microsecond', last_success, ts) / 3600000000 AS hours_since_last_success,
               coalesce(fails_1h, 0) AS fails_1h,
               coalesce(fails_24h, 0) AS fails_24h,
               prior_successes,
               (prior_successes = 0)::INTEGER AS no_history
        FROM history LEFT JOIN fails USING (row_id)"""


def build(con: duckdb.DuckDBPyConnection, events: Path, out: Path, cutoffs: dict) -> None:
    """Write one Parquet file per group of whole users, to keep memory low."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for group in range(GROUPS):
        target = out / f"group_{group:02d}.parquet"
        con.execute(f"COPY ({features_sql(events, group, cutoffs)}) "
                    f"TO '{target.as_posix()}' (FORMAT parquet, COMPRESSION zstd)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", action="store_true", help="use the 1%% user sample")
    folder = PROCESSED / ("sample" if parser.parse_args().sample else "full")
    with connect() as con:
        build(con, folder / "events.parquet", folder / "features", load_split())
        counts = con.execute(f"""SELECT period, count(*) FROM '{folder.as_posix()}/features/*.parquet'
                                 GROUP BY 1 ORDER BY 1""").fetchall()
    print(f"Successful logins with features: {dict(counts)}")


if __name__ == "__main__":
    main()
