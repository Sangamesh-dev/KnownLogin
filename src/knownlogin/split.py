"""The time split: 60% train, 20% validation, 20% test, by number of login rows.

    python -m knownlogin.split            recount both options and check the frozen cutoffs
    python -m knownlogin.split --freeze   write configs/split.json (refused if it exists)

Option A uses the whole file. Option B, the approved one, stops at DATA_END.
"""

import argparse
import hashlib
import json
from pathlib import Path

import duckdb

from knownlogin.audit import DATA_END, EXPECTED_MD5, PROCESSED, connect, fetch_dict, fetch_dicts

PERIODS = ("train", "validation", "test")
SPLIT_FILE = Path("configs/split.json")


def split_hash(frozen: dict) -> str:
    content = {key: value for key, value in frozen.items() if key != "sha256"}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def load_split(path: Path = SPLIT_FILE) -> dict:
    frozen = json.loads(path.read_text(encoding="utf-8"))
    if split_hash(frozen) != frozen["sha256"]:
        raise SystemExit(f"{path} was changed after approval. Stopping.")
    return frozen


def period_sql(cutoffs: dict, ts: str) -> str:
    """SQL that names the period of a timestamp. A cutoff belongs to the later period."""
    return (f"CASE WHEN {ts} < TIMESTAMP '{cutoffs['validation_start']}' THEN 'train' "
            f"WHEN {ts} < TIMESTAMP '{cutoffs['test_start']}' THEN 'validation' ELSE 'test' END")


def find_cutoffs(con: duckdb.DuckDBPyConnection) -> dict:
    rows = con.execute("SELECT count(*) FROM usable").fetchone()[0]
    cutoffs = {}
    for name, percent in (("validation_start", 60), ("test_start", 80)):
        cutoffs[name] = con.execute(f"""
            SELECT strftime("Login Timestamp", '%Y-%m-%d %H:%M:%S.%g') FROM usable
            ORDER BY "Login Timestamp" LIMIT 1 OFFSET {rows * percent // 100}""").fetchone()[0]
    if cutoffs["validation_start"] >= cutoffs["test_start"]:
        raise ValueError(f"Cutoffs do not leave a validation period: {cutoffs}")
    return cutoffs


def propose(con: duckdb.DuckDBPyConnection, raw: Path, end: str | None = None) -> dict:
    """Cutoffs and counts for logins before end, or for the whole file."""
    before_end = f"WHERE \"Login Timestamp\" < TIMESTAMP '{end}'" if end else ""
    con.execute(f"CREATE OR REPLACE TEMP VIEW usable AS FROM '{raw.as_posix()}' {before_end}")
    cutoffs = find_cutoffs(con)
    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW logins AS
        SELECT *, {period_sql(cutoffs, '"Login Timestamp"')} AS period FROM usable""")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE per_user AS
        SELECT "User ID" AS user_id, count(*) AS n,
               min("Login Timestamp") FILTER ("Login Successful") AS first_success
        FROM logins GROUP BY 1""")
    periods = {}
    for period in PERIODS:
        periods[period] = fetch_dict(con, f"""
            SELECT count(*) AS "rows",
                   strftime(min("Login Timestamp"), '%Y-%m-%d %H:%M:%S.%g') AS first_login,
                   strftime(max("Login Timestamp"), '%Y-%m-%d %H:%M:%S.%g') AS last_login,
                   count(DISTINCT "User ID") AS users,
                   count(*) FILTER ("Login Successful") AS successful_logins,
                   count(*) FILTER ("Is Account Takeover") AS takeovers,
                   count(*) FILTER ("Is Account Takeover" AND "Login Successful")
                       AS successful_takeovers,
                   count(*) FILTER ("Is Account Takeover" AND "Login Successful"
                                    AND first_success < "Login Timestamp")
                       AS successful_takeovers_with_history
            FROM logins JOIN per_user ON user_id = "User ID" WHERE period = '{period}'""")

    total = sum(p["rows"] for p in periods.values())
    heavy = fetch_dicts(con, f"""
        SELECT "User ID" AS user_id, count(*) AS "rows", count(*) / {total} AS share_of_rows,
               count(*) FILTER ("Login Successful") AS successful_logins,
               count(*) FILTER (period = 'train') AS train_rows,
               count(*) FILTER (period = 'validation') AS validation_rows,
               count(*) FILTER (period = 'test') AS test_rows
        FROM logins WHERE "User ID" IN (SELECT user_id FROM per_user WHERE n * 100 > {total})
        GROUP BY 1 ORDER BY 2 DESC""")
    return {
        "cutoffs": cutoffs,
        "periods": periods,
        "accounts_over_1_percent": heavy,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--freeze", action="store_true", help="save the approved cutoffs")
    args = parser.parse_args()

    folder = PROCESSED / "full"
    with connect() as con:
        options = {"A_whole_file": propose(con, folder / "raw.parquet"),
                   "B_labelled_months": propose(con, folder / "raw.parquet", DATA_END)}
    (folder / "split.json").write_text(json.dumps(options, indent=2), encoding="utf-8")
    print(json.dumps(options, indent=2))

    approved = {"source_md5": EXPECTED_MD5, **options["B_labelled_months"]["cutoffs"],
                "data_end": DATA_END}
    approved["sha256"] = split_hash(approved)
    if args.freeze:
        if SPLIT_FILE.exists():
            raise SystemExit(f"{SPLIT_FILE} already exists and is frozen. Not overwriting it.")
        SPLIT_FILE.write_text(json.dumps(approved, indent=2) + "\n", encoding="utf-8")
    if load_split() != approved:
        raise SystemExit("The data gives different cutoffs from the frozen ones. Stopping.")
    print(f"Frozen cutoffs match the data: {approved['sha256']}")


if __name__ == "__main__":
    main()
