"""Simulated attackers who already have the correct password.

    python -m knownlogin.simulate

Each attack takes a real successful login, keeps its user and time, and replaces the
attacker's fields. Types A to D are described in docs/decision-rule.md. "original" rows keep
every field and are used to check that the simulator leaves no fingerprint.

Every attack gets its own copy of the victim's earlier logins, so it never enters a real
history, and the unchanged week 1 feature code runs on that copy.
"""

import json
from pathlib import Path

import duckdb

from knownlogin import features, rules
from knownlogin.audit import PROCESSED, connect, fetch_dict
from knownlogin.split import load_split, period_sql

SEED = 2022
SIZES = {"train": 20_000, "validation": 10_000}
KINDS = {"train": ("A", "B"), "validation": ("A", "B", "C", "D")}
# A fixed hash puts each user in one of three pools. Pool 2 is only for attacks in the test period.
POOLS = {"train": 0, "validation": 1}
DONOR_TRIES = 20
MAX_RATE_GAP = 0.0075

NETWORK = "ip, country, asn"
DEVICE = "device, os, browser"
# A fixed random order of logins, for drawing victims.
DRAW = f"hash(row_id, 'victim', {SEED})"


def load_logins(con: duckdb.DuckDBPyConnection, folder: Path, cutoffs: dict) -> None:
    """All successful logins before the test period, with cleaned values for comparing."""
    known = {name: features.known_sql(name) for name in ("ip", "country", "asn", "device")}
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE good AS
        SELECT row_id, user_id, ts, {period_sql(cutoffs, "ts")} AS period, {NETWORK}, {DEVICE},
               {known["ip"]} AS known_ip, {known["country"]} AS known_country,
               {known["asn"]} IS NOT NULL AS asn_is_known,
               -- NULL if any part is unknown
               {known["device"]} || '|' || {features.family_sql("os")} || '|'
                   || {features.family_sql("browser")} AS combo
        FROM '{folder.as_posix()}/events.parquet'
        WHERE success AND ts < TIMESTAMP '{cutoffs["test_start"]}'""")


def pick_victims(con: duckdb.DuckDBPyConnection, folder: Path, sizes: dict,
                 pools: dict = POOLS) -> None:
    """Draw logins with history at random and keep one per user, until the size is reached."""
    pool = " OR ".join(f"(good.period = '{p}' AND hash(user_id) % 3 = {n})" for p, n in pools.items())
    size = " ".join(f"WHEN '{p}' THEN {n}" for p, n in sizes.items())
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE victims AS
        SELECT * EXCLUDE (draw) FROM (
            SELECT good.*, {DRAW} AS draw FROM good
            JOIN '{folder.as_posix()}/features/*.parquet' AS f USING (row_id)
            WHERE f.no_history = 0 AND ({pool})
            QUALIFY row_number() OVER (PARTITION BY good.period, user_id ORDER BY draw, row_id) = 1)
        QUALIFY row_number() OVER (PARTITION BY period ORDER BY draw, row_id)
                <= CASE period {size} END""")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE past AS
        SELECT v.row_id AS victim_row_id, good.*
        FROM victims v JOIN good ON good.user_id = v.user_id AND good.ts < v.ts""")
    # The most common value wins, and the most recent one breaks a tie.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE usual_country AS
        SELECT victim_row_id, known_country AS usual_country FROM past
        WHERE known_country IS NOT NULL GROUP BY victim_row_id, known_country
        QUALIFY row_number() OVER (PARTITION BY victim_row_id
                                   ORDER BY count(*) DESC, max(ts) DESC) = 1""")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE usual_device AS
        SELECT victim_row_id, arg_max(device, ts) AS device, arg_max(os, ts) AS os,
               arg_max(browser, ts) AS browser
        FROM past WHERE combo IS NOT NULL GROUP BY victim_row_id, combo
        QUALIFY row_number() OVER (PARTITION BY victim_row_id
                                   ORDER BY count(*) DESC, max(ts) DESC) = 1""")


def add_donor_attacks(con: duckdb.DuckDBPyConnection, kind: str) -> None:
    """Try up to 20 random logins of other users per victim and use the first that fits."""
    country = "" if kind == "A" else ", known_country"
    same_country = "" if kind == "A" else "AND d.known_country = u.usual_country"
    periods = ", ".join(f"'{p}'" for p, kinds in KINDS.items() if kind in kinds)
    new_device = "" if kind == "C" else """
              AND NOT EXISTS (FROM seen s WHERE s.victim_row_id = v.row_id AND s.combo = d.combo)"""
    source = "k" if kind == "C" else "d"
    con.execute(f"""
        INSERT INTO attacks
        WITH donors AS (
            SELECT *, row_number() OVER (PARTITION BY period {country} ORDER BY row_id) AS n,
                   count(*) OVER (PARTITION BY period {country}) AS total
            FROM good WHERE known_ip IS NOT NULL AND known_country IS NOT NULL AND asn_is_known
                        AND combo IS NOT NULL
        ), totals AS (
            SELECT DISTINCT period {country}, total FROM donors
        ), tries AS (
            SELECT v.*, u.usual_country, t.try,
                   (hash(v.row_id, '{kind}', t.try, {SEED}) % d.total)::BIGINT + 1 AS n
            FROM victims v JOIN usual_country u ON u.victim_row_id = v.row_id
            JOIN totals d ON d.period = v.period {same_country}
            CROSS JOIN range({DONOR_TRIES}) AS t(try)
            WHERE v.period IN ({periods})
        )
        SELECT '{kind}' AS kind, v.row_id AS victim_row_id, d.row_id AS donor_row_id,
               d.ip, d.country, d.asn, {source}.device, {source}.os, {source}.browser
        FROM tries v
        JOIN donors d ON d.period = v.period AND d.n = v.n
             {same_country.replace("u.usual_country", "v.usual_country")}
        {"JOIN usual_device k ON k.victim_row_id = v.row_id" if kind == "C" else ""}
        WHERE d.user_id <> v.user_id
              AND NOT EXISTS (FROM seen s WHERE s.victim_row_id = v.row_id
                                            AND s.known_ip = d.known_ip) {new_device}
        QUALIFY row_number() OVER (PARTITION BY v.row_id ORDER BY v.try) = 1""")


def build_attacks(con: duckdb.DuckDBPyConnection, target: Path) -> None:
    # "New" means not in the victim's earlier logins, nor in the login being replaced.
    con.execute("""CREATE OR REPLACE TEMP TABLE seen AS
                   SELECT victim_row_id, known_ip, combo FROM past
                   UNION SELECT row_id, known_ip, combo FROM victims""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE attacks AS
                    SELECT 'original' AS kind, row_id AS victim_row_id, NULL::BIGINT AS donor_row_id,
                           {NETWORK}, {DEVICE} FROM victims""")
    for kind in ("A", "B", "C"):
        add_donor_attacks(con, kind)
    periods = ", ".join(f"'{p}'" for p, kinds in KINDS.items() if "D" in kinds)
    con.execute(f"""
        INSERT INTO attacks
        SELECT 'D', victim_row_id, past.row_id, {", ".join(f"past.{c}" for c in
                                                           f"{NETWORK}, {DEVICE}".split(", "))}
        FROM past JOIN victims v ON v.row_id = victim_row_id AND v.period IN ({periods})
        QUALIFY row_number() OVER (PARTITION BY victim_row_id
            ORDER BY hash(victim_row_id, 'D', past.row_id, {SEED}), past.row_id) = 1""")

    expected = " ".join(f"WHEN '{p}' THEN {len(kinds) + 1}" for p, kinds in KINDS.items())
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE attacks AS
        SELECT row_number() OVER (ORDER BY a.victim_row_id, a.kind) AS attack_id, a.kind, v.period,
               a.victim_row_id, a.donor_row_id, v.user_id, v.ts,
               a.ip, a.country, a.asn, a.device, a.os, a.browser,
               a.kind <> 'original' AND {features.known_sql("a.country")} <> u.usual_country AS abroad,
               count(*) OVER (PARTITION BY a.victim_row_id) = CASE v.period {expected} END AS complete
        FROM attacks a JOIN victims v ON v.row_id = a.victim_row_id
        LEFT JOIN usual_country u ON u.victim_row_id = a.victim_row_id""")
    con.execute(f"COPY attacks TO '{target.as_posix()}' (FORMAT parquet)")


def write_worlds(con: duckdb.DuckDBPyConnection, folder: Path, target: Path) -> None:
    """One invented user per attack: the victim's earlier logins, then the attack itself."""
    fields = f"{NETWORK}, {DEVICE}"
    con.execute(f"""
        COPY (
            WITH fails AS (
                -- Features only look at failures in the last 24 hours.
                SELECT v.row_id AS victim_row_id, e.ts, {", ".join(f"e.{c}" for c in fields.split(", "))}
                FROM victims v JOIN '{folder.as_posix()}/events.parquet' e
                     ON e.user_id = v.user_id AND NOT e.success
                     AND e.ts < v.ts AND e.ts >= v.ts - INTERVAL 24 HOURS
            ), history AS (
                SELECT victim_row_id, ts, true AS success, {fields} FROM past
                UNION ALL SELECT victim_row_id, ts, false, {fields} FROM fails
            )
            SELECT attack_id AS row_id, attack_id AS user_id, ts, true AS success, {fields}
            FROM attacks
            UNION ALL
            SELECT (SELECT max(attack_id) FROM attacks) + row_number() OVER (), attack_id,
                   h.ts, h.success, {", ".join(f"h.{c}" for c in fields.split(", "))}
            FROM attacks JOIN history h USING (victim_row_id)
        ) TO '{target.as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")


def summarise(con: duckdb.DuckDBPyConnection) -> dict:
    summary = {}
    for period, kinds in KINDS.items():
        counts = fetch_dict(con, f"""
            SELECT count(*) FILTER (kind = 'original') AS victims,
                   count(*) FILTER (kind = 'original' AND complete) AS complete_victims,
                   count(*) FILTER (kind = 'original' AND NOT complete) AS dropped_victims,
                   count(*) FILTER (kind = 'A' AND abroad) / count(*) FILTER (kind = 'A')
                       AS share_of_a_from_abroad,
                   {", ".join(f"count(*) FILTER (kind = '{k}') AS built_{k}" for k in kinds)}
            FROM attacks WHERE period = '{period}'""")
        built = {k: counts.pop(f"built_{k}") for k in kinds}
        summary[period] = {**counts, "built": built,
                           "skipped": {k: counts["victims"] - n for k, n in built.items()}}
    return summary


def build(con: duckdb.DuckDBPyConnection, folder: Path, cutoffs: dict,
          sizes: dict = SIZES, pools: dict = POOLS) -> dict:
    """Write attacks, their copied histories and their features to folder/sim."""
    sim = folder / "sim"
    sim.mkdir(exist_ok=True)
    load_logins(con, folder, cutoffs)
    pick_victims(con, folder, sizes, pools)
    build_attacks(con, sim / "attacks.parquet")
    write_worlds(con, folder, sim / "events.parquet")
    features.build(con, sim / "events.parquet", sim / "features", cutoffs)
    return summarise(con)


def check(con: duckdb.DuckDBPyConnection, folder: Path, cutoffs: dict,
          sizes: dict = SIZES, pools: dict = POOLS) -> dict:
    """Do unchanged victims look exactly like the real logins they are? Attacks are not scored."""
    sim = folder / "sim"
    rules.score(con, folder / "features", folder / "events.parquet")
    threshold = rules.pick_threshold(con)["threshold"]
    differs = " OR ".join(f"new.{c} IS DISTINCT FROM old.{c}"
                          for c in ["period", *features.FEATURE_COLUMNS])
    result = {}
    for period in KINDS:
        exact = fetch_dict(con, f"""
            SELECT count(*) AS originals, count(*) FILTER ({differs}) AS feature_mismatches
            FROM '{sim.as_posix()}/attacks.parquet' a
            LEFT JOIN '{sim.as_posix()}/features/*.parquet' new ON new.row_id = a.attack_id
            LEFT JOIN '{folder.as_posix()}/features/*.parquet' old ON old.row_id = a.victim_row_id
            WHERE a.kind = 'original' AND a.period = '{period}'""")
        rates = fetch_dict(con, f"""
            SELECT (SELECT avg((score >= {threshold})::INTEGER) FROM scored
                    WHERE period = '{period}' AND no_history = 0) AS normal_returning_rate,
                   (SELECT avg((s.score >= {threshold})::INTEGER) FROM scored s
                    JOIN '{sim.as_posix()}/attacks.parquet' a ON a.victim_row_id = s.row_id
                    WHERE a.kind = 'original' AND a.period = '{period}') AS originals_rate,
                   -- The same random draw without the one-login-per-user rule.
                   (SELECT avg((score >= {threshold})::INTEGER) FROM (
                        FROM scored WHERE period = '{period}' AND no_history = 0
                                          AND hash(user_id) % 3 = {pools[period]}
                        ORDER BY {DRAW}, row_id LIMIT {sizes[period]}))
                       AS rate_without_one_per_user""")
        gap = rates["originals_rate"] - rates["normal_returning_rate"]
        result[period] = {**exact, **rates, "gap": gap, "rate_ok": abs(gap) <= MAX_RATE_GAP}
    return result


def main() -> None:
    folder = PROCESSED / "full"
    cutoffs = load_split()
    with connect() as con:
        result = {"seed": SEED, "built": build(con, folder, cutoffs),
                  "fingerprint_checks": check(con, folder, cutoffs)}
    (folder / "simulate.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    checks = result["fingerprint_checks"].values()
    if any(c["feature_mismatches"] for c in checks):
        raise SystemExit("STOP: unchanged victims do not get their week 1 features.")
    if not all(c["rate_ok"] for c in checks):
        raise SystemExit("STOP: unchanged victims are not challenged at the normal rate.")
    print("Fingerprint checks passed.")


if __name__ == "__main__":
    main()
