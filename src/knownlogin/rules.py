"""Weighted rules, with the threshold set on train and the challenge rate checked on validation.

    python -m knownlogin.rules            full data
    python -m knownlogin.rules --sample   the 1% user sample

The weights come from docs/threat-model.md, not from takeover labels. Detection is not
measured here: this module never sees a label.
"""

import argparse
import json
from pathlib import Path

import duckdb

from knownlogin.audit import PROCESSED, connect, fetch_dict, fetch_dicts
from knownlogin.split import load_split

# (reason code, weight, SQL condition on the features, plain-English reason)
RULES = [
    ("NEW_COUNTRY", 40, "country_share = 0", "First login from this country"),
    ("FAILED_BURST", 25, "fails_1h >= 3 OR fails_24h >= 10", "Many failed attempts just before"),
    ("NEW_DEVICE_TYPE", 20, "new_device_type = 1", "First login from this type of device"),
    ("NEW_NETWORK", 15, "asn_share = 0", "First login through this network provider"),
    ("NEW_SOFTWARE", 15, "new_os = 1 OR browser_share = 0",
     "First login with this operating system or browser"),
    ("NEW_IP", 10, "new_ip = 1", "First login from this IP address"),
    ("UNUSUAL_HOUR", 5, "hour_share < 0.05 AND prior_successes >= 10",
     "Unusual time of day for this user"),
]
MAX_CHALLENGE_RATE = 0.05


def score(con: duckdb.DuckDBPyConnection, features: Path, events: Path) -> None:
    """Create the table scored: one row per login with its score and reason codes."""
    # Unknown values are NULL, and a rule whose condition is NULL does not fire.
    points = " + ".join(f"CASE WHEN {condition} THEN {weight} ELSE 0 END"
                        for _, weight, condition, _ in RULES)
    reasons = ", ".join(f"CASE WHEN {condition} THEN '{code}' END"
                        for code, _, condition, _ in RULES)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE scored AS
        SELECT row_id, user_id, period, no_history, {points} AS score,
               list_filter([{reasons}], lambda reason: reason IS NOT NULL) AS reasons
        FROM '{features.as_posix()}/*.parquet'
        JOIN (SELECT row_id, user_id FROM '{events.as_posix()}') USING (row_id)""")


def pick_threshold(con: duckdb.DuckDBPyConnection) -> dict:
    """The lowest score that challenges at most 5% of successful train logins."""
    counts = con.execute("""SELECT score, count(*) FROM scored WHERE period = 'train'
                            GROUP BY 1 ORDER BY 1 DESC""").fetchall()
    total = sum(n for _, n in counts)
    picked = {"threshold": counts[0][0] + 1, "train_rate": 0.0, "next_lower": None}
    challenged = 0
    for value, n in counts:
        challenged += n
        rate = challenged / total
        if rate > MAX_CHALLENGE_RATE:
            return picked | {"next_lower": {"threshold": value, "train_rate": rate}}
        picked = {"threshold": value, "train_rate": rate, "next_lower": None}
    return picked


def challenge_rates(con: duckdb.DuckDBPyConnection, threshold: int,
                    big_accounts: list[int]) -> dict:
    """Rates over all successful logins, logins with history, and first logins."""
    result = {}
    for period in ("train", "validation"):
        result[period] = {}
        for name, skipped in (("all_accounts", []), ("without_big_accounts", big_accounts)):
            result[period][name] = fetch_dict(con, f"""
                SELECT count(*) AS successful_logins,
                       count(*) FILTER (hit) AS challenged,
                       count(*) FILTER (hit) / count(*) AS rate,
                       count(*) FILTER (no_history = 0) AS with_history,
                       count(*) FILTER (hit AND no_history = 0) AS with_history_challenged,
                       count(*) FILTER (hit AND no_history = 0)
                           / nullif(count(*) FILTER (no_history = 0), 0) AS with_history_rate,
                       count(*) FILTER (no_history = 1) AS first_logins,
                       count(*) FILTER (hit AND no_history = 1) AS first_logins_challenged,
                       count(*) FILTER (hit AND no_history = 1)
                           / nullif(count(*) FILTER (no_history = 1), 0) AS first_logins_rate
                FROM (SELECT *, score >= {threshold} AS hit FROM scored
                      WHERE period = '{period}'
                        AND NOT list_contains({skipped}::BIGINT[], user_id))""")
    return result


def find_big_accounts(con: duckdb.DuckDBPyConnection, events: Path) -> list[int]:
    """Accounts holding over 1% of all usable login rows."""
    rows = con.execute(f"""
        SELECT user_id FROM '{events.as_posix()}' GROUP BY 1
        HAVING count(*) * 100 > (SELECT count(*) FROM '{events.as_posix()}')""").fetchall()
    return [user for (user,) in rows]


def evaluate(con: duckdb.DuckDBPyConnection, folder: Path) -> dict:
    events = folder / "events.parquet"
    score(con, folder / "features", events)
    picked = pick_threshold(con)
    big_accounts = find_big_accounts(con, events)
    fired = {code: fetch_dict(con, f"""
                SELECT count(*) FILTER (period = 'train' AND list_contains(reasons, '{code}'))
                           / count(*) FILTER (period = 'train') AS train,
                       count(*) FILTER (period = 'validation' AND list_contains(reasons, '{code}'))
                           / count(*) FILTER (period = 'validation') AS validation
                FROM scored""") for code, _, _, _ in RULES}
    top_reasons = fetch_dicts(con, f"""
        SELECT array_to_string(reasons, ' + ') AS reasons, count(*) AS logins
        FROM scored WHERE period = 'validation' AND score >= {picked["threshold"]}
        GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 5""")
    return {
        "split_sha256": load_split()["sha256"],
        **picked,
        "big_accounts": big_accounts,
        "challenge_rates": challenge_rates(con, picked["threshold"], big_accounts),
        "share_of_logins_firing_each_rule": fired,
        "most_common_reasons_for_a_validation_challenge": top_reasons,
        "detection": "not measured yet",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", action="store_true", help="use the 1%% user sample")
    folder = PROCESSED / ("sample" if parser.parse_args().sample else "full")
    with connect() as con:
        result = evaluate(con, folder)
    (folder / "rules.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
