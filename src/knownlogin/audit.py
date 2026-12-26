"""Convert the raw zip to Parquet and audit it.

    python -m knownlogin.audit --head 100000   first rows only, to test the conversion
    python -m knownlogin.audit                 full conversion and audit
    python -m knownlogin.audit --sample        about 1% of users, all their logins
"""

import argparse
import hashlib
import itertools
import json
import shutil
import zipfile
from pathlib import Path

import duckdb

RAW_ZIP = Path("data/raw/rba-dataset.zip")
PROCESSED = Path("data/processed")
SPILL = PROCESSED / "spill"
CSV_NAME = "rba-dataset.csv"
EXPECTED_MD5 = "cc1b1078b3929650e6c08678caffcc57"
MEMORY_LIMIT = "6GB"

# Takeover labels stop in November 2020, so nothing after that month is used.
DATA_END = "2020-12-01 00:00:00.000"

# Names and types detected from the file. The conversion fails if any row disagrees.
CSV_COLUMNS = [
    ("index", "BIGINT"),
    ("Login Timestamp", "TIMESTAMP"),
    ("User ID", "BIGINT"),
    ("Round-Trip Time [ms]", "DOUBLE"),
    ("IP Address", "VARCHAR"),
    ("Country", "VARCHAR"),
    ("Region", "VARCHAR"),
    ("City", "VARCHAR"),
    ("ASN", "BIGINT"),
    ("User Agent String", "VARCHAR"),
    ("Browser Name and Version", "VARCHAR"),
    ("OS Name and Version", "VARCHAR"),
    ("Device Type", "VARCHAR"),
    ("Login Successful", "BOOLEAN"),
    ("Is Attack IP", "BOOLEAN"),
    ("Is Account Takeover", "BOOLEAN"),
]

# The only columns feature code may read: no labels, attack flag, RTT, region or city.
EVENT_COLUMNS = {
    "row_id": "index",
    "user_id": "User ID",
    "ts": "Login Timestamp",
    "success": "Login Successful",
    "ip": "IP Address",
    "country": "Country",
    "asn": "ASN",
    "device": "Device Type",
    "os": "OS Name and Version",
    "browser": "Browser Name and Version",
}


def connect(spill: Path = SPILL) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{MEMORY_LIMIT}'")
    con.execute(f"SET temp_directory = '{spill.as_posix()}'")
    con.execute("SET threads = 8")
    con.execute("SET preserve_insertion_order = false")
    return con


def fetch_dicts(con: duckdb.DuckDBPyConnection, query: str) -> list[dict]:
    """Run a query and return each row as a dict of column name to value."""
    result = con.execute(query)
    names = [column[0] for column in result.description]
    return [dict(zip(names, row)) for row in result.fetchall()]


def fetch_dict(con: duckdb.DuckDBPyConnection, query: str) -> dict:
    """The same for a query that returns exactly one row."""
    [row] = fetch_dicts(con, query)
    return row


def check_md5(path: Path) -> None:
    with open(path, "rb") as f:
        actual = hashlib.file_digest(f, "md5").hexdigest()
    if actual != EXPECTED_MD5:
        raise SystemExit(f"MD5 of {path} is {actual}, expected {EXPECTED_MD5}. Stopping.")


def extract_csv(zip_path: Path, csv_path: Path, max_rows: int | None = None) -> None:
    with zipfile.ZipFile(zip_path) as z:
        needed = 2 * z.getinfo(CSV_NAME).file_size
        free = shutil.disk_usage(csv_path.parent).free
        if free < needed:
            raise SystemExit(f"Need {needed / 1e9:.0f} GB free disk, have {free / 1e9:.0f} GB.")
        with z.open(CSV_NAME) as source, open(csv_path, "wb") as target:
            if max_rows is None:
                shutil.copyfileobj(source, target, 16 * 1024 * 1024)
            else:
                target.writelines(itertools.islice(source, max_rows + 1))


def convert(con: duckdb.DuckDBPyConnection, zip_path: Path, out: Path,
            max_rows: int | None = None) -> None:
    """Write raw.parquet (all columns) and events.parquet (allowed columns) into out."""
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "extracted.csv"
    partial = out / "raw.partial.parquet"
    raw = out / "raw.parquet"
    try:
        extract_csv(zip_path, csv_path, max_rows)
        with open(csv_path, encoding="utf-8") as f:
            header = f.readline().rstrip("\r\n").split(",")
        if header != [name for name, _ in CSV_COLUMNS]:
            raise SystemExit(f"Unexpected columns in {CSV_NAME}: {header}")
        types = ", ".join(f"'{name}': '{kind}'" for name, kind in CSV_COLUMNS)
        con.execute(f"""
            COPY (SELECT * FROM read_csv('{csv_path.as_posix()}', header = true,
                                         delim = ',', quote = '"', escape = '"',
                                         columns = {{{types}}}))
            TO '{partial.as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")
    finally:
        csv_path.unlink(missing_ok=True)

    # The index must run 0..n-1 with no gaps, or rows were lost or invented.
    check = fetch_dict(con, f"""
        SELECT count(*) AS n, count(DISTINCT "index") AS ids, min("index") AS lo, max("index") AS hi
        FROM '{partial.as_posix()}'""")
    if not (check["n"] == check["ids"] == check["hi"] + 1 and check["lo"] == 0):
        raise SystemExit(f"Row check failed after conversion: {check}")
    partial.replace(raw)
    write_events(con, raw, out / "events.parquet")


def write_events(con: duckdb.DuckDBPyConnection, raw: Path, events: Path) -> None:
    columns = ", ".join(f'"{source}" AS {name}' for name, source in EVENT_COLUMNS.items())
    con.execute(f"""COPY (SELECT {columns} FROM '{raw.as_posix()}'
                      WHERE "Login Timestamp" < TIMESTAMP '{DATA_END}')
                TO '{events.as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")


def write_sample(con: duckdb.DuckDBPyConnection, raw: Path, out: Path) -> None:
    """Keep every login of about 1% of users, chosen by a fixed hash of the user."""
    out.mkdir(parents=True, exist_ok=True)
    sample = out / "raw.parquet"
    con.execute(f"""COPY (SELECT * FROM '{raw.as_posix()}' WHERE hash("User ID") % 100 = 0)
                TO '{sample.as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")
    write_events(con, sample, out / "events.parquet")


def count_missing(con: duckdb.DuckDBPyConnection) -> dict:
    missing = {}
    for name, _ in CSV_COLUMNS:
        text = f'lower(trim("{name}"::VARCHAR))'
        missing[name] = fetch_dict(con, f"""
            SELECT count(*) FILTER ("{name}" IS NULL OR {text} = '') AS "empty",
                   count(*) FILTER ({text} = '-') AS "dash",
                   count(*) FILTER ({text} IN ('unknown', 'other')) AS "unknown_or_other"
            FROM logins""")
    return missing


def count_takeovers(con: duckdb.DuckDBPyConnection) -> dict:
    """Counts only. The features of takeover rows are never looked at."""
    takeovers = fetch_dict(con, """
        SELECT count(*) AS "rows",
               count(*) FILTER ("Login Successful") AS successful,
               count(DISTINCT "User ID") AS users,
               strftime(max("Login Timestamp"), '%Y-%m-%d %H:%M:%S.%g') AS "last",
               count(*) FILTER (first_success < "Login Timestamp") AS with_earlier_success,
               count(*) FILTER ("Login Successful" AND first_success < "Login Timestamp")
                   AS successful_with_earlier_success
        FROM logins JOIN per_user ON user_id = "User ID"
        WHERE "Is Account Takeover" """)
    takeovers["by_month"] = fetch_dicts(con, """
        SELECT strftime("Login Timestamp", '%Y-%m') AS month,
               count(*) AS logins,
               count(*) FILTER ("Is Account Takeover") AS takeovers,
               count(*) FILTER ("Is Account Takeover" AND "Login Successful") AS successful,
               count(*) FILTER ("Is Account Takeover" AND "Login Successful"
                                AND first_success < "Login Timestamp")
                   AS successful_with_earlier_success
        FROM logins JOIN per_user ON user_id = "User ID" GROUP BY 1 ORDER BY 1""")
    return takeovers


def audit(con: duckdb.DuckDBPyConnection, raw: Path) -> dict:
    con.execute(f"CREATE OR REPLACE TEMP VIEW logins AS FROM '{raw.as_posix()}'")
    result = fetch_dict(con, """
        SELECT count(*) AS "rows",
               count(DISTINCT "User ID") AS users,
               strftime(min("Login Timestamp"), '%Y-%m-%d %H:%M:%S.%g') AS first_login,
               strftime(max("Login Timestamp"), '%Y-%m-%d %H:%M:%S.%g') AS last_login,
               count(*) FILTER ("Login Successful") AS successful_logins,
               count(*) FILTER (NOT "Login Successful") AS failed_logins
        FROM logins""")
    result["missing"] = count_missing(con)

    # Exact duplicates must share user and timestamp, so only those rows are compared in full.
    every_column = ", ".join(f'"{name}"' for name, _ in CSV_COLUMNS if name != "index")
    result |= fetch_dict(con, f"""
        WITH shared AS (
            SELECT "User ID", "Login Timestamp" FROM logins GROUP BY ALL HAVING count(*) > 1
        ), candidates AS (
            SELECT {every_column} FROM logins SEMI JOIN shared USING ("User ID", "Login Timestamp")
        ), copies AS (
            SELECT count(*) AS n FROM candidates GROUP BY {every_column}
        )
        SELECT (SELECT count(*) FROM candidates) AS rows_sharing_user_and_timestamp,
               (SELECT coalesce(sum(n - 1), 0)::BIGINT FROM copies) AS exact_duplicate_rows""")

    con.execute("""
        CREATE OR REPLACE TEMP TABLE per_user AS
        SELECT "User ID" AS user_id, count(*) AS n, count(*) FILTER ("Login Successful") AS ok,
               min("Login Timestamp") FILTER ("Login Successful") AS first_success
        FROM logins GROUP BY 1""")
    result["logins_per_user"] = fetch_dict(con, """
        SELECT count(*) FILTER (n = 1) AS users_with_one_login,
               count(*) FILTER (ok = 1) AS users_with_one_successful_login,
               count(*) FILTER (ok = 0) AS users_with_no_successful_login,
               avg(n) AS mean, median(n) AS median, quantile_disc(n, 0.9) AS p90,
               quantile_disc(n, 0.99) AS p99, max(n) AS max
        FROM per_user""")
    result["most_active_accounts"] = fetch_dicts(con, f"""
        SELECT user_id, n AS "rows", ok AS successful, n / {result["rows"]} AS share_of_rows
        FROM per_user ORDER BY n DESC, user_id LIMIT 5""")

    result["takeovers"] = count_takeovers(con)
    result["oddities"] = fetch_dict(con, """
        SELECT count(*) FILTER ("ASN" >= 500000) AS asn_500000_or_more,
               count(*) FILTER (starts_with("IP Address", '10.')) AS ip_in_10_0_0_0_8,
               count(*) FILTER ("Device Type" IS NULL OR trim("Device Type") = '')
                   AS empty_device_type
        FROM logins""")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--head", type=int, metavar="N", help="use only the first N rows")
    mode.add_argument("--sample", action="store_true", help="use about 1%% of users")
    args = parser.parse_args()

    full = PROCESSED / "full"
    with connect() as con:
        if args.sample:
            out = PROCESSED / "sample"
            write_sample(con, full / "raw.parquet", out)
        else:
            out = PROCESSED / "head" if args.head else full
            check_md5(RAW_ZIP)
            convert(con, RAW_ZIP, out, args.head)
        result = audit(con, out / "raw.parquet")
    (out / "audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
