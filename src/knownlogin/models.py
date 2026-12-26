"""Isolation Forest and XGBoost on the 12 approved features.

Training reads only feature files and simulated attacks. Neither holds takeover labels, so some
"normal" train logins are undetected takeovers.
"""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import joblib
import numpy as np
import xgboost
from sklearn.ensemble import IsolationForest

from knownlogin.features import FEATURE_COLUMNS
from knownlogin.simulate import SEED, SIZES

INPUTS = tuple(FEATURE_COLUMNS)
THREADS = 12
CHUNK = 100_000


@dataclass(frozen=True)
class Model:
    kind: str                       # "forest" or "xgboost"
    settings: dict
    fill: dict[str, float]          # what a missing input becomes: the train median
    core: IsolationForest | xgboost.Booster = field(repr=False)
    inputs: tuple[str, ...] = INPUTS

    def score(self, X: np.ndarray) -> np.ndarray:
        """Higher means more suspicious."""
        check_inputs(X, self.inputs)
        if self.kind == "xgboost":
            return self.core.inplace_predict(X, predict_type="margin").astype(np.float64)
        # scikit-learn's own threads add up trees in a random order, which changes the last
        # digits. Splitting the rows instead gives the same scores every time.
        with ThreadPoolExecutor(THREADS) as pool:
            parts = pool.map(self.core.score_samples,
                             (X[i:i + CHUNK] for i in range(0, len(X), CHUNK)))
            return -np.concatenate(list(parts))


def check_inputs(X: np.ndarray, inputs: tuple[str, ...]) -> None:
    if X.shape[1] != len(inputs):
        raise ValueError(f"Expected {len(inputs)} inputs, got {X.shape[1]}")


def fit(kind: str, settings: dict, X: np.ndarray, y: np.ndarray | None, fill: dict,
        inputs: tuple[str, ...] = INPUTS) -> Model:
    """Fewer inputs than INPUTS are only for the recipe checks. Those models are never saved."""
    check_inputs(X, inputs)
    if kind == "forest":
        core = IsolationForest(
            n_estimators=settings["trees"], max_samples=min(settings["logins_per_tree"], len(X)),
            max_features=settings["input_share"], random_state=SEED, n_jobs=THREADS).fit(X)
        core.n_jobs = None
    else:
        weight = settings["attack_weight"]
        if weight == "balanced":
            weight = float((y == 0).sum() / (y == 1).sum())
        core = xgboost.train(
            {"objective": "binary:logistic", "tree_method": "hist", "learning_rate": 0.1,
             "subsample": 0.8, "colsample_bytree": 0.8, "max_depth": settings["depth"],
             "scale_pos_weight": weight, "seed": SEED, "nthread": THREADS},
            xgboost.DMatrix(X, label=y), num_boost_round=settings["trees"])
    return Model(kind, settings, fill, core, inputs)


def load_real(con: duckdb.DuckDBPyConnection, folder: Path, end: str) -> None:
    """Create the table real: every successful login before end, with its features."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE real AS
        SELECT row_id, e.user_id, e.ts, {", ".join(f"f.{c}" for c in INPUTS)}
        FROM '{folder.as_posix()}/features/*.parquet' f
        JOIN '{folder.as_posix()}/events.parquet' e USING (row_id)
        WHERE e.ts < TIMESTAMP '{end}'""")


def medians(con: duckdb.DuckDBPyConnection, rows: str) -> dict[str, float]:
    values = con.execute(f"SELECT {', '.join(f'median({c})' for c in INPUTS)} FROM {rows}").fetchone()
    return {c: float(v) for c, v in zip(INPUTS, values, strict=True)}


def matrix(con: duckdb.DuckDBPyConnection, rows: str, fill: dict,
           key: str = "row_id") -> tuple[np.ndarray, np.ndarray]:
    """Row ids and inputs, in a fixed order, with missing values filled."""
    inputs = ", ".join(f"coalesce({c}, {fill[c]!r})::FLOAT AS {c}" for c in INPUTS)
    data = con.execute(f"SELECT {key} AS id, {inputs} FROM {rows} ORDER BY id").fetchnumpy()
    return data["id"], np.column_stack([data[c] for c in INPUTS])


def pick_normal(con: duckdb.DuckDBPyConnection, before: str, per_pool: int = SIZES["train"],
                word: str = "normal") -> None:
    """Create the table normal: real logins drawn exactly like the simulator draws victims.

    One random login per user, then the first per_pool of each user pool. A different word gives
    a different fixed random order. docs/decision-rule.md says why this method is used.
    """
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE normal AS
        SELECT * EXCLUDE (draw) FROM (
            SELECT *, hash(row_id, '{word}', {SEED}) AS draw FROM real
            WHERE no_history = 0 AND ts < TIMESTAMP '{before}'
            QUALIFY row_number() OVER (PARTITION BY user_id ORDER BY draw, row_id) = 1)
        QUALIFY row_number() OVER (PARTITION BY hash(user_id) % 3 ORDER BY draw, row_id)
                <= {per_pool}""")


def attack_rows(sim: Path, kinds: str, period: str) -> str:
    """SQL for simulated attacks with their features."""
    return (f"(SELECT f.* EXCLUDE (period), a.kind, a.ts, a.attack_id "
            f"FROM '{sim.as_posix()}/features/*.parquet' f "
            f"JOIN '{sim.as_posix()}/attacks.parquet' a ON a.attack_id = f.row_id "
            f"WHERE a.period = '{period}' AND a.kind IN ({', '.join(repr(k) for k in kinds)}))")


def xgboost_rows(con: duckdb.DuckDBPyConnection, sim: Path, before: str, fill: dict,
                 per_pool: int = SIZES["train"], kinds: str = "AB",
                 all_normal: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Inputs, 0 for normal or 1 for attack, and row ids. Only A and B are ever trained on."""
    if not set(kinds) <= set("AB"):
        raise ValueError(f"Only A and B may be used for training, not {kinds}")
    attacks = attack_rows(sim, kinds, "train")
    (late,) = con.execute(f"SELECT count(*) FROM {attacks} WHERE ts >= TIMESTAMP '{before}'").fetchone()
    if late:
        raise ValueError(f"{late} training attacks are later than {before}")
    pick_normal(con, before, per_pool)
    normal = f"real WHERE no_history = 0 AND ts < TIMESTAMP '{before}'" if all_normal else "normal"
    normal_ids, normal_X = matrix(con, normal, fill)
    attack_ids, attack_X = matrix(con, attacks, fill)
    y = np.r_[np.zeros(len(normal_ids), np.float32), np.ones(len(attack_ids), np.float32)]
    return np.r_[normal_X, attack_X], y, np.r_[normal_ids, attack_ids]


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(model: Model, folder: Path, name: str) -> dict:
    """Write the model file and return what is needed to load it safely."""
    if model.inputs != INPUTS:
        raise ValueError("Only models with all 12 inputs may be saved")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.{'json' if model.kind == 'xgboost' else 'joblib'}"
    if model.kind == "xgboost":
        model.core.save_model(path)
    else:
        # scikit-learn has no safe format of its own, so load() checks the hash first.
        joblib.dump(model.core, path)
    return {"kind": model.kind, "settings": model.settings, "inputs": list(model.inputs),
            "fill": model.fill, "file": path.name, "sha256": file_hash(path)}


def load(saved: dict, folder: Path) -> Model:
    """Load a saved model, but only if its file is exactly the one that was locked."""
    path = folder / saved["file"]
    if file_hash(path) != saved["sha256"]:
        raise SystemExit(f"{path} does not match its locked hash. Stopping.")
    if tuple(saved["inputs"]) != INPUTS:
        raise SystemExit(f"{path} was not trained on the 12 approved inputs. Stopping.")
    if saved["kind"] == "xgboost":
        core = xgboost.Booster(model_file=path)
        core.set_param({"nthread": THREADS})
    else:
        core = joblib.load(path)
    return Model(saved["kind"], saved["settings"], saved["fill"], core)
