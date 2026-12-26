"""Choose the ML settings on validation and lock them in configs/models.json.

    python -m knownlogin.tune                 try all settings, choose, run the recipe checks
    python -m knownlogin.tune --fingerprint   only check that simulated victims look normal

Real takeover labels are never read. Every detection number is on simulated attacks from the
validation period.
"""

import argparse
import json
from itertools import product
from pathlib import Path

import duckdb
import numpy as np
from sklearn.metrics import roc_auc_score

from knownlogin import compare, models, rules
from knownlogin.audit import PROCESSED, connect
from knownlogin.models import INPUTS
from knownlogin.split import load_split

LOCK_FILE = Path("configs/models.json")
MODEL_FOLDER = PROCESSED / "full" / "models"

# Simpler settings come first, because the first one wins a tie.
SETTINGS = {
    "forest": [{"trees": t, "logins_per_tree": n, "input_share": s}
               for t, n, s in product((100, 300), (256, 2_048, 16_384), (0.5, 1.0))],
    "xgboost": [{"depth": d, "trees": t, "attack_weight": w}
                for d, t, w in product((3, 5, 7), (200, 600), (1, "balanced"))],
}
DEVICE_INPUTS = ("new_device_type", "new_os", "browser_share")

AUC_RANGE = (0.48, 0.52)
AUC_SETTINGS = {"depth": 4, "trees": 100, "attack_weight": 1}


def held_out_users(users: np.ndarray) -> np.ndarray:
    """True for the logins of a random 30% of users."""
    names = np.unique(users)
    picked = np.random.default_rng(models.SEED).random(len(names)) < 0.3
    return picked[np.searchsorted(names, users)]


def gain(model: models.Model) -> dict[str, float]:
    """Share of the model's total improvement that came from each input, largest first."""
    raw = model.core.get_score(importance_type="total_gain")
    total = sum(raw.values()) or 1
    shares = {name: raw.get(f"f{i}", 0) / total for i, name in enumerate(model.inputs)}
    return dict(sorted(shares.items(), key=lambda item: -item[1]))


def held_out_auc(X: np.ndarray, victim: np.ndarray, users: np.ndarray) -> dict:
    """0.5 means a small XGBoost cannot tell victims from normal rows."""
    test = held_out_users(users)
    model = models.fit("xgboost", AUC_SETTINGS, X[~test], victim[~test].astype(np.float32),
                       dict.fromkeys(INPUTS, 0.0))
    return {"auc": float(roc_auc_score(victim[test], model.score(X[test]))),
            "held_out_normal": int((~victim[test]).sum()), "held_out_victims": int(victim[test].sum()),
            "gain": gain(model)}


def fingerprint(con: duckdb.DuckDBPyConnection, sim: Path, before: str, fill: dict) -> dict:
    """Compare XGBoost's normal rows with simulated victims whose fields were not changed."""
    models.pick_normal(con, before)
    normal_ids, normal_X = models.matrix(con, "normal", fill)
    originals = models.attack_rows(sim, ("original",), "train")
    victim_ids, victim_X = models.matrix(con, originals, fill)
    users = dict(con.execute("SELECT row_id, user_id FROM normal").fetchall())
    victims = dict(con.execute(f"""SELECT attack_id, user_id FROM '{sim.as_posix()}/attacks.parquet'
                                   WHERE kind = 'original' AND period = 'train'""").fetchall())
    all_users = np.array([users[i] for i in normal_ids] + [victims[i] for i in victim_ids])
    victim = np.r_[np.zeros(len(normal_ids), bool), np.ones(len(victim_ids), bool)]
    return held_out_auc(np.r_[normal_X, victim_X], victim, all_users)


def add_scores(con: duckdb.DuckDBPyConnection, table: str, key: str, ids: np.ndarray,
               scores: dict[str, np.ndarray]) -> None:
    """Add one column per model to logins or attacks. Logins without a score get NULL."""
    con.register("incoming", {"id": ids, **scores})
    con.execute(f"""CREATE OR REPLACE TEMP TABLE {table} AS
                    SELECT {table}.*, incoming.* EXCLUDE (id)
                    FROM {table} LEFT JOIN incoming ON incoming.id = {table}.{key}""")
    con.unregister("incoming")


def best(tried: list[dict], kind: str) -> dict:
    return max((t for t in tried if t["kind"] == kind), key=lambda t: t["average_abc"])


def better_model(winners: dict[str, dict]) -> str:
    return max(("forest", "xgboost"), key=lambda kind: winners[kind]["average_abc"])


def judge(con: duckdb.DuckDBPyConnection, column: str) -> dict:
    """Validation results at the highest challenge rate that is not above the rules' rate."""
    budget = compare.challenge_rate(con, "rules", compare.RULES_THRESHOLD, "validation")["challenged"]
    cutoff = compare.pick_cutoff(con, column, "validation", budget)
    rate = compare.challenge_rate(con, column, cutoff, "validation")
    found = compare.detection(con, column, cutoff, rate["returning"], "kind")
    return {**rate, "caught": {k: found[k]["rate"] for k in "ABCD"},
            "average_abc": sum(found[k]["rate"] for k in compare.AVERAGED) / len(compare.AVERAGED),
            "unchanged_victims": found["original"]["rate"]}


def train_cutoff(con: duckdb.DuckDBPyConnection, column: str) -> float:
    """The lowest cutoff that challenges at most 5% of all successful train logins."""
    (logins,) = con.execute("SELECT count(*) FROM logins WHERE period = 'train'").fetchone()
    return compare.pick_cutoff(con, column, "train", int(rules.MAX_CHALLENGE_RATE * logins))


def recipe_checks(con: duckdb.DuckDBPyConnection, sim: Path, before: str, fill: dict,
                  settings: dict, logins: tuple, attacks: tuple) -> dict:
    """Retrain the chosen XGBoost settings in other ways. None of these can be chosen."""
    without = {name: tuple(c for c in INPUTS if c not in dropped) for name, dropped in (
        ("without new_ip", ("new_ip",)), ("without device and software", DEVICE_INPUTS))}
    variants = {"as chosen": ({}, INPUTS), "trained on A only": ({"kinds": "A"}, INPUTS),
                **{name: ({}, inputs) for name, inputs in without.items()},
                "trained on all normal logins": ({"all_normal": True}, INPUTS)}
    made, login_scores, attack_scores = {}, {}, {}
    for i, (name, (rows, inputs)) in enumerate(variants.items()):
        X, y, _ = models.xgboost_rows(con, sim, before, fill, **rows)
        keep = [INPUTS.index(c) for c in inputs]
        made[name] = models.fit("xgboost", settings, X[:, keep], y, fill, inputs)
        login_scores[f"check_{i}"] = made[name].score(logins[1][:, keep])
        attack_scores[f"check_{i}"] = made[name].score(attacks[1][:, keep])
    add_scores(con, "logins", "row_id", logins[0], login_scores)
    add_scores(con, "attacks", "attack_id", attacks[0], attack_scores)
    return {name: {**judge(con, f"check_{i}"), "gain": gain(made[name])}
            for i, name in enumerate(variants)}


def search(con: duckdb.DuckDBPyConnection, train_X: np.ndarray, X: np.ndarray, y: np.ndarray,
           fill: dict, logins: tuple, attacks: tuple) -> tuple[list[dict], dict[str, models.Model]]:
    """Fit every setting, then keep the best of each kind as the columns forest and xgboost."""
    fitted, login_scores, attack_scores = {}, {}, {}
    for kind, settings_list in SETTINGS.items():
        for i, settings in enumerate(settings_list):
            name = f"{kind}_{i}"
            fitted[name] = (models.fit(kind, settings, train_X, None, fill)
                            if kind == "forest" else models.fit(kind, settings, X, y, fill))
            login_scores[name] = fitted[name].score(logins[1])
            attack_scores[name] = fitted[name].score(attacks[1])
    add_scores(con, "logins", "row_id", logins[0], login_scores)
    add_scores(con, "attacks", "attack_id", attacks[0], attack_scores)
    tried = [{"name": n, "kind": m.kind, "settings": m.settings, **judge(con, n)}
             for n, m in fitted.items()]
    names = {kind: best(tried, kind)["name"] for kind in SETTINGS}
    add_scores(con, "attacks", "attack_id", attacks[0],
               {kind: attack_scores[n] for kind, n in names.items()})
    return tried, {kind: fitted[n] for kind, n in names.items()}


def run(con: duckdb.DuckDBPyConnection, folder: Path, target: Path, cutoffs: dict) -> dict:
    """Do everything on train and validation, save both models and return what gets locked."""
    sim, before = folder / "sim", cutoffs["validation_start"]
    train = f"real WHERE no_history = 0 AND ts < TIMESTAMP '{before}'"
    models.load_real(con, folder, cutoffs["test_start"])
    fill = models.medians(con, train)
    seen = fingerprint(con, sim, before, fill)
    if not AUC_RANGE[0] <= seen["auc"] <= AUC_RANGE[1]:
        raise SystemExit(f"STOP: XGBoost can tell normal rows from simulated victims: {seen}")

    compare.score_everything(con, folder, cutoffs)
    train_rows = models.matrix(con, train, fill)
    logins = models.matrix(con, f"real WHERE no_history = 0 AND ts >= TIMESTAMP '{before}'", fill)
    attacks = models.matrix(
        con, models.attack_rows(sim, ("original", *"ABCD"), "validation"), fill)
    X, y, _ = models.xgboost_rows(con, sim, before, fill)

    tried, chosen = search(con, train_rows[1], X, y, fill, logins, attacks)
    # The two winners are also scored on train, to set their thresholds.
    add_scores(con, "logins", "row_id", np.r_[train_rows[0], logins[0]],
               {k: np.r_[m.score(train_rows[1]), m.score(logins[1])] for k, m in chosen.items()})
    cuts = {"rules": compare.RULES_THRESHOLD,
            **{m: train_cutoff(con, m) for m in ("freeman", *chosen)}}
    budget = compare.challenge_rate(con, "rules", cuts["rules"], "validation")["challenged"]
    table, victims = compare.measure(con, {
        **{m: (m, c) for m, c in cuts.items()},
        **{f"{m}: comparison only": (m, compare.pick_cutoff(con, m, "validation", budget))
           for m in cuts if m != "rules"}})
    return {
        "label": compare.LABEL, "seed": models.SEED, "split_sha256": cutoffs["sha256"],
        "fingerprint": seen, "complete_victims": victims,
        "xgboost_rows": {"normal": int((y == 0).sum()), "attacks": int((y == 1).sum())},
        "chosen_model": better_model({kind: best(tried, kind) for kind in SETTINGS}), "train_cutoffs": cuts,
        "models": {k: models.save(m, target, k) for k, m in chosen.items()},
        "validation": table, "all_settings": tried,
        "importance": gain(chosen["xgboost"]),
        "recipe_checks": recipe_checks(con, sim, before, fill, chosen["xgboost"].settings,
                                       logins, attacks),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fingerprint", action="store_true", help="run only the first check")
    only_check = parser.parse_args().fingerprint
    folder, cutoffs = PROCESSED / "full", load_split()
    before = cutoffs["validation_start"]
    with connect() as con:
        if only_check:
            models.load_real(con, folder, before)
            fill = models.medians(con, "real WHERE no_history = 0")
            print(json.dumps(fingerprint(con, folder / "sim", before, fill), indent=2))
            return
        locked = run(con, folder, MODEL_FOLDER, cutoffs)
    LOCK_FILE.write_text(json.dumps(locked, indent=2) + "\n", encoding="utf-8")
    for t in locked["all_settings"]:
        print(f"{t['name']:11} {t['overall']:.2%} "
              + " ".join(f"{k}={v:.1%}" for k, v in t["caught"].items())
              + f" ABC={t['average_abc']:.2%} unchanged={t['unchanged_victims']:.1%} {t['settings']}")
    print("chosen:", locked["chosen_model"])


if __name__ == "__main__":
    main()
