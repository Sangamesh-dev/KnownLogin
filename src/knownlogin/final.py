"""The final test: rules, Freeman, Isolation Forest and XGBoost on the test period.

    python -m knownlogin.final --rehearse    pretend that validation is the test period
    python -m knownlogin.final --open-test   the real test; needs committed, locked models

Settings, models and train thresholds come from configs/models.json and are never changed here.
Only this module and walkforward.py read real takeover labels. They are used to count what a
finished method caught, and for nothing else.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import duckdb

from knownlogin import compare, decide, features, freeman, models, rules, simulate, tune
from knownlogin.audit import DATA_END, PROCESSED, connect, fetch_dict
from knownlogin.split import load_split

METHODS = ("rules", "freeman", "forest", "xgboost")
LIVE_FOLDER = Path("models/live")
VERSION = "1.0.0"
# From docs/evaluation-plan.md: with earlier history, and all successful takeovers.
TEST_TAKEOVERS = {"with_history": 11, "all": 16}


def locked_commit() -> str:
    """The last commit that changed code or settings. Refuses to go on if anything is uncommitted."""
    def git(*words: str) -> str:
        return subprocess.run(["git", *words], capture_output=True, text=True, check=True).stdout

    changed = git("status", "--porcelain", "--", "src", "configs", "docs", "pyproject.toml")
    if changed:
        raise SystemExit(f"STOP: commit these files before the test is opened:\n{changed}")
    return git("log", "-1", "--format=%H", "--", "src", "configs", "pyproject.toml").strip()


def real_takeovers(con: duckdb.DuckDBPyConnection, start: str, end: str) -> list[int]:
    """Row ids of successful real takeovers. The only place where labels are read."""
    raw = (PROCESSED / "full" / "raw.parquet").as_posix()
    return [row for (row,) in con.execute(f"""
        SELECT "index" FROM '{raw}' WHERE "Is Account Takeover" AND "Login Successful"
        AND "Login Timestamp" >= TIMESTAMP '{start}' AND "Login Timestamp" < TIMESTAMP '{end}'
        ORDER BY 1""").fetchall()]


def link(source: Path, target: Path) -> None:
    """Show a file or a folder of files in a second place without copying it."""
    if source.is_dir():
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        for file in source.iterdir():
            os.link(file, target / file.name)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        os.link(source, target)


def changed_features(con: duckdb.DuckDBPyConnection, old: Path, new: Path) -> int:
    """Earlier logins whose features are missing or different in the new files. Must be 0."""
    differs = " OR ".join(f"new.{c} IS DISTINCT FROM old.{c}" for c in features.FEATURE_COLUMNS)
    return fetch_dict(con, f"""
        SELECT count(*) FILTER (new.row_id IS NULL OR {differs}) AS n
        FROM '{old.as_posix()}/*.parquet' old
        LEFT JOIN '{new.as_posix()}/*.parquet' new USING (row_id)""")["n"]


def count_caught(con: duckdb.DuckDBPyConnection, method: str, cutoff: float,
                 takeovers: list[int]) -> dict:
    """Real takeovers caught, for those with earlier history and for all, with 95% intervals."""
    row = con.execute(f"""
        SELECT count(*) FILTER (no_history = 0), count(*) FILTER (no_history = 0 AND {method} >= $cut),
               count(*), count(*) FILTER ({method} >= $cut)
        FROM logins WHERE period = 'validation' AND list_contains($rows, row_id)""",
        {"cut": cutoff, "rows": takeovers}).fetchone()
    return {name: {"caught": caught, "of": of,
                   "interval": compare.wilson(caught, of) if of else None}
            for name, of, caught in (("with_history", *row[:2]), ("all", *row[2:]))}


def judge(con: duckdb.DuckDBPyConnection, locked: dict, takeovers: list[int]) -> dict:
    """Compare all four methods on tables logins and attacks and apply the decision rule."""
    ml = locked["chosen_model"]
    cuts = {m: (m, locked["train_cutoffs"][m]) for m in METHODS}

    def matched(method: str, opponent: str, cutoff: float) -> float:
        budget = compare.challenge_rate(con, opponent, cutoff, "validation")["challenged"]
        return compare.pick_cutoff(con, method, "validation", budget)

    rules_cut = cuts["rules"][1]
    level = {f"{m}: comparison only": (m, matched(m, "rules", rules_cut)) for m in METHODS[1:]}
    freeman_cut = level["freeman: comparison only"][1]
    against_freeman = {"freeman": ("freeman", freeman_cut),
                       ml: (ml, matched(ml, "freeman", freeman_cut))}

    table, victims = compare.measure(con, cuts | level)
    second, _ = compare.measure(con, against_freeman, reference="freeman")
    for name, (method, cutoff) in (cuts | level).items():
        table[name]["real_takeovers"] = count_caught(con, method, cutoff, takeovers)
    for name, (method, cutoff) in against_freeman.items():
        second[name]["real_takeovers"] = count_caught(con, method, cutoff, takeovers)
    for setting in (*table.values(), *second.values()):
        # ML is only scored on the judged period here. Train rates are in configs/models.json.
        del setting["train"], setting["next_lower"]["train"]

    def duel(ours: dict, theirs: dict) -> dict:
        return {"rates": (ours["validation"]["overall"], theirs["validation"]["overall"]),
                "difference": ours["difference_from_rules_abc"],
                "by_kind": {k: (ours["detection"][k]["rate"], theirs["detection"][k]["rate"])
                            for k in "ABCD"},
                "takeovers": (ours["real_takeovers"]["all"]["caught"],
                              theirs["real_takeovers"]["all"]["caught"])}

    decision = decide.decide(
        ml_rules=duel(table[f"{ml}: comparison only"], table["rules"]),
        ml_freeman=duel(second[ml], second["freeman"]),
        freeman_rules=duel(table["freeman: comparison only"], table["rules"]))
    return {"complete_victims": victims, "methods": table, "ml_against_freeman": second,
            "decision": decision | {"method": ml if decision["goes_live"] == "ml"
                                    else decision["goes_live"]}}


def run(con: duckdb.DuckDBPyConnection, source: Path, work: Path, model_folder: Path,
        locked: dict, train_split: dict, judged: dict, pools: dict,
        takeovers: list[int]) -> dict:
    """Score every method on the period from judged["validation_start"] to judged["test_start"].

    Existing code calls the judged period "validation" and everything before it "train", so
    moving the two dates is enough. Freeman's counts still come from the train period only.
    """
    loaded = {kind: models.load(saved, model_folder) for kind, saved in locked["models"].items()}
    link(source / "events.parquet", work / "events.parquet")
    features.build(con, work / "events.parquet", work / "features", judged)
    if n := changed_features(con, source / "features", work / "features"):
        raise SystemExit(f"STOP: {n} earlier logins no longer have the same features.")
    built = simulate.build(con, work, judged, pools=pools)["validation"]
    checks = simulate.check(con, work, judged, pools=pools)["validation"]
    if checks["feature_mismatches"] or not checks["rate_ok"]:
        raise SystemExit(f"STOP: the simulator checks failed: {checks}")

    compare.score_everything(con, work, judged, fit_cutoffs=train_split)
    if n := compare.unchanged_victims_differ(con):
        raise SystemExit(f"STOP: {n} unchanged victims do not get the scores of real logins.")
    models.load_real(con, work, judged["test_start"])
    fill = loaded["forest"].fill
    if any(m.fill != fill for m in loaded.values()):
        raise SystemExit("STOP: the locked models fill missing values differently.")
    for table, key, rows in (
            ("logins", "row_id", f"real WHERE no_history = 0 "
                                 f"AND ts >= TIMESTAMP '{judged['validation_start']}'"),
            ("attacks", "attack_id", models.attack_rows(work / "sim", ("original", *"ABCD"),
                                                        "validation"))):
        ids, X = models.matrix(con, rows, fill)
        tune.add_scores(con, table, key, ids, {k: m.score(X) for k, m in loaded.items()})
    return {"seed": models.SEED, "split_sha256": train_split.get("sha256"),
            "attacks_built": built, "fingerprint_checks": checks,
            **judge(con, locked, takeovers)}


def save_live(con: duckdb.DuckDBPyConnection, method: str, locked: dict, model_folder: Path,
              events: Path, split: dict, commit: str, target: Path = LIVE_FOLDER) -> dict:
    """Save the winner with its train threshold in a form that an API can load."""
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    if method in locked["models"]:
        saved = locked["models"][method]
        shutil.copy(model_folder / saved["file"], target / saved["file"])
        models.load(saved, target)
    else:
        if method == "freeman":
            content = freeman.fit(con, events, split)
            rows = con.execute("FROM global_counts ORDER BY feature, value").fetchall()
            content["counts"] = {name: {v: n for f, v, n in rows if f == name}
                                 for name in freeman.COLUMNS}
        else:
            content = {"rules": [dict(zip(("code", "weight", "condition", "text"), r, strict=True))
                                 for r in rules.RULES]}
        path = target / f"{method}.json"
        path.write_text(json.dumps(content, indent=1), encoding="utf-8")
        saved = {"kind": method, "file": path.name, "sha256": models.file_hash(path),
                 "inputs": list(freeman.COLUMNS if method == "freeman" else models.INPUTS)}
    live = {"version": VERSION, "method": method, "threshold": locked["train_cutoffs"][method],
            "challenge_when": "score >= threshold, or no history unless it is the first login of an account of "
                              "at most 30 days. Analysts: always",
            "threshold_from": f"successful logins before {split['validation_start']}",
            "locked_commit": commit, "split_sha256": split.get("sha256"), **saved}
    (target / "live.json").write_text(json.dumps(live, indent=2) + "\n", encoding="utf-8")
    return live


def invented_takeovers(con: duckdb.DuckDBPyConnection, folder: Path, start: str,
                       end: str) -> list[int]:
    """Random logins that stand in for takeovers in a rehearsal. No real label is read."""
    models.load_real(con, folder, end)
    return [row for (row,) in con.execute(f"""
        SELECT row_id FROM real WHERE ts >= TIMESTAMP '{start}'
        QUALIFY row_number() OVER (PARTITION BY no_history ORDER BY hash(row_id, 'pretend'))
                <= CASE no_history WHEN 0 THEN {TEST_TAKEOVERS["with_history"]}
                   ELSE {TEST_TAKEOVERS["all"] - TEST_TAKEOVERS["with_history"]} END
        ORDER BY 1""").fetchall()]


def check_rehearsal(con: duckdb.DuckDBPyConnection, result: dict, locked: dict,
                    full: Path, work: Path) -> dict[str, bool]:
    """Does the test code give exactly the results that are already known for validation?"""
    week2 = json.loads((full / "compare.json").read_text(encoding="utf-8"))["settings"]
    again, _ = compare.measure(con, compare.choose_settings(con))
    again = json.loads(json.dumps(again))
    known = locked["validation"]

    def same(name: str) -> bool:
        mine = json.loads(json.dumps(result["methods"][name]))
        return all(mine[k] == known[name][k] for k in (
            "cutoff", "validation", "random_would_catch", "detection", "same_victims_unchanged",
            "average_abc", "difference_from_rules_abc"))

    def content(folder: Path) -> tuple:
        return con.execute(f"SELECT count(*), sum(hash(a)::HUGEINT) "
                           f"FROM '{folder.as_posix()}/sim/attacks.parquet' a").fetchone()

    return {"same simulated attacks as week 2": content(full) == content(work),
            "rules match week 2 exactly": again["rules"] == week2["rules"],
            "freeman matches week 2 exactly": all(again[n] == week2[n] for n in week2 if n != "rules"),
            "forest matches the settings search": same("forest") and same("forest: comparison only"),
            "xgboost matches the settings search": same("xgboost") and same("xgboost: comparison only")}


def show(result: dict) -> None:
    print(f"{result['label']}, {result['complete_victims']} victims")
    for name, s in result["methods"].items():
        kinds = " ".join(f"{k}={d['rate']:.1%}" for k, d in s["detection"].items())
        real = " ".join(f"{d['caught']}/{d['of']}" for d in s["real_takeovers"].values())
        print(f"{name:25} rate {s['validation']['overall']:.2%} "
              f"returning/random {s['random_would_catch']:.2%} | {kinds} "
              f"| ABC {s['average_abc']['rate']:.1%} | takeovers {real}")
    for name, conditions in result["decision"]["conditions"].items():
        for c in conditions:
            print(f"{name}: {c['condition']}: {'PASS' if c['pass'] else 'FAIL'} ({c['measured']})")
    print("goes live:", result["decision"]["method"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--rehearse", action="store_true", help="use validation, not the test")
    choice.add_argument("--open-test", action="store_true", help="score the real test period")
    rehearse = parser.parse_args().rehearse

    split, full = load_split(), PROCESSED / "full"
    locked = json.loads(tune.LOCK_FILE.read_text(encoding="utf-8"))
    lock_hash = hashlib.sha256(tune.LOCK_FILE.read_bytes()).hexdigest()
    with connect() as con:
        if rehearse:
            work = PROCESSED / "rehearsal"
            takeovers = invented_takeovers(con, full, split["validation_start"], split["test_start"])
            result = run(con, full, work, tune.MODEL_FOLDER, locked, split, split,
                         {"train": 0, "validation": 1}, takeovers)
            result = {"label": "REHEARSAL on validation, with invented takeovers", **result,
                      "matches": check_rehearsal(con, result, locked, full, work)}
        else:
            commit, work = locked_commit(), PROCESSED / "test"
            judged = {"validation_start": split["test_start"], "test_start": DATA_END}
            takeovers = real_takeovers(con, split["test_start"], DATA_END)
            result = {"label": "simulated attacks and real takeovers, test period",
                      "locked_commit": commit, "locked_settings_sha256": lock_hash,
                      **run(con, full, work, tune.MODEL_FOLDER, locked, split, judged,
                            {"train": 0, "validation": 2}, takeovers)}
            found = {k: v["of"] for k, v in
                     result["methods"]["rules"]["real_takeovers"].items()}
            if found != TEST_TAKEOVERS:
                raise SystemExit(f"STOP: expected {TEST_TAKEOVERS} takeovers, found {found}")
            result["live"] = save_live(con, result["decision"]["method"], locked,
                                       tune.MODEL_FOLDER, full / "events.parquet", split, commit)
    (work / "final.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    show(result)
    if rehearse:
        print(json.dumps(result["matches"], indent=2))
        if not all(result["matches"].values()):
            raise SystemExit("STOP: the rehearsal does not give the known validation results.")


if __name__ == "__main__":
    main()
