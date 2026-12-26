"""What the live rules would do at other cutoffs, for the "What if?" preview in the web app.

    python -m knownlogin.cutoffs

Run knownlogin.simulate first. Everything is measured on the validation period. The test period and
real takeover labels are never read. The live cutoff stays the one from week 1, whatever this shows.
"""

import json
from pathlib import Path

import duckdb

from knownlogin import compare, rules
from knownlogin.audit import PROCESSED, connect
from knownlogin.split import load_split
from knownlogin.tune import LOCK_FILE

TARGET = Path("reports/cutoffs.json")
LABEL = "measured on synthesized research data, validation period"
KINDS = "ABCD"


def load(con: duckdb.DuckDBPyConnection, folder: Path) -> None:
    """Create logins and attacks, as knownlogin.compare expects them, with only the rules' score."""
    sim = folder / "sim"
    rules.score(con, folder / "features", folder / "events.parquet")
    con.execute("""CREATE OR REPLACE TEMP TABLE logins AS
                   SELECT period, no_history, score AS rules FROM scored""")
    rules.score(con, sim / "features", sim / "events.parquet")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE attacks AS
                    SELECT a.kind, a.period, a.victim_row_id, a.complete, s.score AS rules
                    FROM '{sim.as_posix()}/attacks.parquet' a JOIN scored s ON s.row_id = a.attack_id""")
    periods = {p for (p,) in con.execute("SELECT period FROM logins UNION SELECT period FROM attacks").fetchall()}
    if not periods <= {"train", "validation"}:
        raise SystemExit(f"STOP: only train and validation may be used here, found {periods}")


def measure(con: duckdb.DuckDBPyConnection) -> dict:
    """One result for each score that a validation login really got. In between, nothing changes."""
    logins, returning = con.execute("""SELECT count(*), count(*) FILTER (no_history = 0) FROM logins
                                       WHERE period = 'validation'""").fetchone()
    scores = [s for (s,) in con.execute("""SELECT DISTINCT rules FROM logins
        WHERE period = 'validation' AND no_history = 0 AND rules > 0 ORDER BY 1""").fetchall()]
    averages = con.execute(f"""
        SELECT {", ".join(f"avg((rules >= {s})::INTEGER)" for s in scores)} FROM attacks
        WHERE period = 'validation' AND complete AND list_contains($kinds, kind)
        GROUP BY victim_row_id ORDER BY victim_row_id""", {"kinds": list(compare.AVERAGED)}).fetchall()
    per_victim = dict(zip(scores, map(list, zip(*averages, strict=True)), strict=True))
    intervals, _ = compare.bootstrap(per_victim, reference=scores[0])
    found = []
    for s in scores:
        rate = compare.challenge_rate(con, "rules", s, "validation")
        caught = compare.detection(con, "rules", s, rate["returning"], "kind")
        found.append({
            "cutoff": s, **rate,
            "simulated": {k: {name: caught[k][name] for name in ("caught", "of", "rate", "interval")} for k in KINDS},
            "average_abc": {"rate": sum(caught[k]["rate"] for k in compare.AVERAGED) / len(compare.AVERAGED),
                            "interval": intervals[s]}})
    return {"logins": logins, "returning_logins": returning, "victims": len(averages), "cutoffs": found}


def same_as_locked(result: dict, locked: dict) -> bool:
    """The live cutoff must give exactly the validation result that week 3 locked."""
    [live] = [one for one in result["cutoffs"] if one["cutoff"] == compare.RULES_THRESHOLD]
    return (all(live[k] == locked["validation"][k] for k in ("challenged", "overall", "returning"))
            and {k: live["simulated"][k]["caught"] for k in KINDS}
            == {k: locked["detection"][k]["caught"] for k in KINDS})


def main() -> None:
    split = load_split()
    with connect() as con:
        load(con, PROCESSED / "full")
        result = measure(con)
    if not same_as_locked(result, json.loads(LOCK_FILE.read_text(encoding="utf-8"))["validation"]["rules"]):
        raise SystemExit("STOP: the result at the live cutoff is not the one locked in week 3.")
    TARGET.write_text(json.dumps({
        "label": LABEL, "from": split["validation_start"], "until": split["test_start"],
        "split_sha256": split["sha256"], "seed": compare.SEED, "live_cutoff": compare.RULES_THRESHOLD, **result,
    }, indent=1) + "\n", encoding="utf-8", newline="\n")
    for one in result["cutoffs"]:
        print(f"{one['cutoff']:4} all {one['overall']:.2%} returning {one['returning']:.2%} "
              + " ".join(f"{k}={v['rate']:.1%}" for k, v in one["simulated"].items())
              + f" ABC={one['average_abc']['rate']:.1%}")


if __name__ == "__main__":
    main()
