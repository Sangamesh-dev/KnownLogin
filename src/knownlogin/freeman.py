"""Freeman-style baseline: how common is a value globally, and how common for this user?

Freeman et al. 2016, "Who Are You? A Statistical Approach to Measuring User Authenticity",
Eq. 7, doi:10.14722/ndss.2016.23240, without the attack-reputation term, as in Wiefling et al.
2022, Eq. 1, doi:10.1145/3546069:

    score = product of p(value) / p(value | user)  *  p(user | attack) / p(user | legitimate)

It is not an exact reproduction. The differences are listed in reports/week2.md.
Global numbers come from the train period only. Raw IP is not used.
"""

from pathlib import Path

import duckdb

from knownlogin.features import EARLIER, GROUPS, family_sql, known_sql

COLUMNS = {
    "country": known_sql("country"),
    "asn": known_sql("asn"),
    "device": known_sql("device"),
    "os": family_sql("os"),
    "browser": family_sql("browser"),
}


def fit(con: duckdb.DuckDBPyConnection, events: Path, cutoffs: dict) -> dict:
    """Count each value over successful train logins. Creates the table global_counts."""
    train = (f"FROM '{events.as_posix()}' WHERE success "
             f"AND ts < TIMESTAMP '{cutoffs['validation_start']}'")
    counts = " UNION ALL ".join(f"SELECT '{name}' AS feature, {sql} AS value {train}"
                                for name, sql in COLUMNS.items())
    con.execute(f"""CREATE OR REPLACE TEMP TABLE global_counts AS
                    SELECT feature, value, count(*) AS n FROM ({counts})
                    WHERE value IS NOT NULL GROUP BY feature, value""")
    logins, users = con.execute(f"SELECT count(*), count(DISTINCT user_id) {train}").fetchone()
    totals = con.execute("SELECT feature, sum(n)::BIGINT FROM global_counts GROUP BY 1").fetchall()
    return {"train_logins": logins, "train_users": users, "known_values": dict(totals)}


def log_ratio_sql(name: str, total: int, smoothing: str) -> str:
    """ln( p(value) / p(value | user) ), or 0 if the value or the user's past values are unknown."""
    p_global = f"greatest(coalesce({name}_global.n, 0), 1) / {total + 1}"
    p_user = {
        # Main version: a new value falls back to its global frequency.
        "global": f"({name}_same + {p_global}) / ({name}_known + 1)",
        # Freeman's Eq. 8 with one unseen value: a new value counts as if seen once.
        "paper": f"greatest({name}_same, 1) / ({name}_known + 1)",
    }[smoothing]
    return f"CASE WHEN {name} IS NOT NULL AND {name}_known > 0 THEN ln({p_global} / ({p_user})) ELSE 0 END"


def score(con: duckdb.DuckDBPyConnection, events: Path, cutoffs: dict, fitted: dict,
          table: str) -> None:
    """Create a table with the log score of every successful login before the test period.

    First-ever logins get NULL: no method challenges them.
    """
    cleaned = ", ".join(f"{sql} AS {name}" for name, sql in COLUMNS.items())
    history = ", ".join(
        f"count(*) OVER (PARTITION BY user_id, {name} {EARLIER}) AS {name}_same, "
        f"count({name}) OVER (PARTITION BY user_id {EARLIER}) AS {name}_known" for name in COLUMNS)
    joins = " ".join(f"LEFT JOIN global_counts {name}_global ON {name}_global.feature = '{name}' "
                     f"AND {name}_global.value = {name}" for name in COLUMNS)
    user_term = f"ln({fitted['train_logins']} / ({fitted['train_users']} * prior))"
    scores = ", ".join(
        "CASE WHEN prior > 0 THEN " + " + ".join(
            [log_ratio_sql(name, fitted["known_values"].get(name, 0), smoothing) for name in COLUMNS]
            + [user_term]) + f" END AS {column}"
        for column, smoothing in (("freeman", "global"), ("freeman_paper", "paper")))
    con.execute(f"CREATE OR REPLACE TEMP TABLE {table} "
                "(row_id BIGINT, freeman DOUBLE, freeman_paper DOUBLE)")
    for group in range(GROUPS):
        con.execute(f"""
            INSERT INTO {table}
            WITH logins AS (
                SELECT row_id, user_id, ts, {cleaned} FROM '{events.as_posix()}'
                WHERE success AND ts < TIMESTAMP '{cutoffs["test_start"]}'
                      AND hash(user_id) % {GROUPS} = {group}
            ), history AS (
                SELECT *, {history}, count(*) OVER (PARTITION BY user_id {EARLIER}) AS prior
                FROM logins
            )
            SELECT row_id, {scores} FROM history {joins}""")
