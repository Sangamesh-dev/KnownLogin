"""Walk-forward evaluation from docs/evaluation-plan.md: June to November 2020, month by month.

    python -m knownlogin.walkforward             after the final test
    python -m knownlogin.walkforward --rehearse  September only, with invented takeovers

For each month every method is fitted on earlier data only, and its threshold is set on that same
earlier data. Settings are the locked ones. November overlaps with the test period, and so does
part of October, so this is not independent proof and does not change the decision.
"""

import argparse
import json
from pathlib import Path

import duckdb

from knownlogin import compare, final, freeman, models, rules, simulate, tune
from knownlogin.audit import DATA_END, PROCESSED, connect
from knownlogin.split import load_split

MONTHS = ("2020-06-01", "2020-07-01", "2020-08-01", "2020-09-01", "2020-10-01", "2020-11-01",
          "2020-12-01")
# From docs/evaluation-plan.md: with earlier history, and all successful takeovers.
EXPECTED = {"2020-06": (10, 16), "2020-07": (7, 10), "2020-08": (13, 17), "2020-09": (13, 16),
            "2020-10": (12, 14), "2020-11": (5, 8)}


def fit_models(con: duckdb.DuckDBPyConnection, source: Path, work: Path, start: str,
               settings: dict) -> dict[str, models.Model]:
    """Both ML models, trained on logins and simulated attacks from before start."""
    earlier = f"real WHERE no_history = 0 AND ts < TIMESTAMP '{start}'"
    fill = models.medians(con, earlier)
    final.link(source / "events.parquet", work / "events.parquet")
    final.link(source / "features", work / "features")
    # The simulator sees no login from start or later, so no attack can copy one.
    simulate.build(con, work, {"validation_start": start, "test_start": start})
    X, y, _ = models.xgboost_rows(con, work / "sim", start, fill)
    return {"forest": models.fit("forest", settings["forest"],
                                 models.matrix(con, earlier, fill)[1], None, fill),
            "xgboost": models.fit("xgboost", settings["xgboost"], X, y, fill)}


def score_month(con: duckdb.DuckDBPyConnection, source: Path, start: str, end: str,
                fitted: dict[str, models.Model]) -> None:
    """Create logins with all four scores: "train" before start, "validation" for the month."""
    events, month = source / "events.parquet", {"validation_start": start, "test_start": end}
    freeman.score(con, events, month, freeman.fit(con, events, month), "freeman_logins")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE logins AS
        SELECT row_id, if(real.ts < TIMESTAMP '{start}', 'train', 'validation') AS period,
               real.no_history, scored.score AS rules, freeman
        FROM real JOIN scored USING (row_id) JOIN freeman_logins USING (row_id)
        WHERE real.ts < TIMESTAMP '{end}'""")
    ids, X = models.matrix(con, f"real WHERE no_history = 0 AND ts < TIMESTAMP '{end}'",
                           fitted["forest"].fill)
    tune.add_scores(con, "logins", "row_id", ids, {k: m.score(X) for k, m in fitted.items()})


def run(con: duckdb.DuckDBPyConnection, source: Path, work: Path, locked: dict,
        takeovers: list[int], months: tuple[str, ...] = MONTHS) -> dict:
    """source needs events and features for every login before the last month ends."""
    settings = {kind: saved["settings"] for kind, saved in locked["models"].items()}
    models.load_real(con, source, months[-1])
    rules.score(con, source / "features", source / "events.parquet")
    result = {}
    for start, end in zip(months, months[1:]):
        fitted = fit_models(con, source, work / start[:7], start, settings)
        score_month(con, source, start, end, fitted)
        result[start[:7]] = {}
        for method in final.METHODS:
            cutoff = tune.train_cutoff(con, method)
            rates = {p: compare.challenge_rate(con, method, cutoff, p)
                     for p in ("train", "validation")}
            result[start[:7]][method] = {
                "cutoff": cutoff, "earlier_data": rates["train"], "month": rates["validation"],
                "real_takeovers": final.count_caught(con, method, cutoff, takeovers)}
    return {"months": result, "pooled": pool(result)}


def pool(months: dict) -> dict:
    """Add up the months and give 95% intervals for the totals."""
    pooled = {}
    for method in final.METHODS:
        pooled[method] = {}
        for group in ("with_history", "all"):
            counts = [m[method]["real_takeovers"][group] for m in months.values()]
            caught, of = sum(c["caught"] for c in counts), sum(c["of"] for c in counts)
            pooled[method][group] = {"caught": caught, "of": of,
                                     "interval": compare.wilson(caught, of) if of else None}
    return pooled


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rehearse", action="store_true", help="one month, no real takeovers")
    rehearse = parser.parse_args().rehearse
    load_split()
    locked = json.loads(tune.LOCK_FILE.read_text(encoding="utf-8"))
    work = PROCESSED / "walkforward"
    with connect() as con:
        if rehearse:
            source, months = PROCESSED / "rehearsal", ("2020-09-01", "2020-10-01")
            takeovers = final.invented_takeovers(con, source, *months)
            result = run(con, source, work / "rehearsal", locked, takeovers, months)
        else:
            source = PROCESSED / "test"
            tested = source / "final.json"
            if not tested.exists():
                raise SystemExit("STOP: run the final test first.")
            commit = json.loads(tested.read_text(encoding="utf-8"))["locked_commit"]
            if final.locked_commit() != commit:
                raise SystemExit("STOP: code or settings changed after the final test.")
            takeovers = final.real_takeovers(con, MONTHS[0], DATA_END)
            result = {"label": "real takeovers, walk-forward", "locked_commit": commit,
                      **run(con, source, work, locked, takeovers)}
            found = {name: tuple(m["rules"]["real_takeovers"][g]["of"]
                                 for g in ("with_history", "all"))
                     for name, m in result["months"].items()}
            if found != EXPECTED:
                raise SystemExit(f"STOP: expected takeovers {EXPECTED}, found {found}")
    name = "rehearsal.json" if rehearse else "walkforward.json"
    (work / name).write_text(json.dumps(result, indent=2), encoding="utf-8")
    for month, by_method in [*result["months"].items(), ("pooled", None)]:
        for method in final.METHODS:
            entry = by_method[method] if by_method else None
            real = entry["real_takeovers"] if entry else result["pooled"][method]
            rate = f"rate {entry['month']['overall']:.2%} " if entry else ""
            print(f"{month} {method:8} {rate}"
                  + " ".join(f"{g}: {d['caught']}/{d['of']}" for g, d in real.items()))


if __name__ == "__main__":
    main()
