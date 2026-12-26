from datetime import timedelta
from pathlib import Path

import duckdb
import numpy as np
import pytest

from knownlogin import audit, models, simulate
from knownlogin.features import FEATURE_COLUMNS
from test_features import CUTOFFS
from test_simulate import VALIDATION_START, World, crowd

SMALL = {"forest": {"trees": 20, "logins_per_tree": 64, "input_share": 1.0},
         "xgboost": {"depth": 3, "trees": 10, "attack_weight": 1}}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    folder = tmp_path_factory.mktemp("models") / "w"
    made = World(folder, crowd(users=300))
    made.folder = folder
    return made


@pytest.fixture
def con(world, tmp_path):
    with audit.connect(tmp_path / "spill") as connection:
        models.load_real(connection, world.folder, CUTOFFS["test_start"])
        yield connection


def rows(count=400, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.random((count, 12), dtype=np.float32)
    return X, (X[:, 0] > 0.7).astype(np.float32)


def fitted(kind, seed=0):
    X, y = rows(seed=seed)
    return models.fit(kind, SMALL[kind], X, y, dict.fromkeys(models.INPUTS, 0.5))


# --- inputs ---

def test_models_get_exactly_the_12_approved_inputs():
    assert list(models.INPUTS) == FEATURE_COLUMNS and len(models.INPUTS) == 12
    assert not set(models.INPUTS) & {"row_id", "user_id", "ip", "ts", "period"}


@pytest.mark.parametrize("kind", ["forest", "xgboost"])
def test_a_different_number_of_inputs_is_refused(kind):
    model = fitted(kind)
    with pytest.raises(ValueError, match="inputs"):
        model.score(rows()[0][:, :11])
    with pytest.raises(ValueError, match="inputs"):
        models.fit(kind, SMALL[kind], rows()[0][:, :11], rows()[1], model.fill)


def test_missing_values_become_the_train_median(con):
    con.execute("UPDATE real SET browser_share = NULL WHERE row_id = (SELECT min(row_id) FROM real)")
    fill = models.medians(con, "real WHERE no_history = 0")
    assert fill["browser_share"] == con.execute(
        "SELECT median(browser_share) FROM real WHERE no_history = 0").fetchone()[0]
    ids, X = models.matrix(con, "real", fill)
    assert ids[0] == min(ids) and X.shape[1] == 12 and not np.isnan(X).any()
    assert X[0, models.INPUTS.index("browser_share")] == np.float32(fill["browser_share"])


# --- which rows are used for training ---

def test_normal_rows_are_drawn_exactly_like_the_victims(world, con):
    sizes = {"train": 25, "validation": 5}
    simulate.load_logins(con, world.folder, CUTOFFS)
    simulate.pick_victims(con, world.folder, sizes)
    models.pick_normal(con, CUTOFFS["validation_start"], per_pool=25, word="victim")
    mine = con.execute("SELECT row_id FROM normal WHERE hash(user_id) % 3 = 0 ORDER BY 1").fetchall()
    victims = con.execute("SELECT row_id FROM victims WHERE period = 'train' ORDER BY 1").fetchall()
    assert mine == victims and len(mine) == 25


def test_normal_rows_have_history_come_from_train_and_use_each_user_once(world, con):
    models.pick_normal(con, CUTOFFS["validation_start"], per_pool=20)
    drawn = con.execute("SELECT row_id, user_id, no_history FROM normal").fetchall()
    assert len(drawn) == 60 and len({user for _, user, _ in drawn}) == 60
    assert all(world.rows[row]["ts"] < VALIDATION_START and none == 0 for row, _, none in drawn)


def test_only_train_a_and_b_attacks_reach_training(world, con):
    X, y, ids = models.xgboost_rows(con, world.folder / "sim", CUTOFFS["validation_start"],
                                    models.medians(con, "real"), per_pool=20)
    used = {a["attack_id"]: a for a in world.attacks}
    attacks = [used[i] for i in ids[y == 1]]
    assert {a["kind"] for a in attacks} == {"A", "B"}
    assert {a["period"] for a in attacks} == {"train"}
    assert len(attacks) == sum(a["period"] == "train" and a["kind"] in "AB" for a in world.attacks)
    assert all(world.rows[i]["ts"] < VALIDATION_START for i in ids[y == 0])


def test_a_later_attack_stops_training(world, con):
    earlier = str(VALIDATION_START - timedelta(days=15))
    with pytest.raises(ValueError, match="later"):
        models.xgboost_rows(con, world.folder / "sim", earlier, models.medians(con, "real"), 20)


def test_training_files_hold_no_labels_and_training_code_never_opens_the_labelled_file(world):
    assert not (world.folder / "raw.parquet").exists()   # everything above ran without it
    banned = {"is account takeover", "is attack ip", "takeover", "label"}
    for path in world.folder.rglob("*.parquet"):
        names = {c[0].lower() for c in duckdb.execute(
            f"DESCRIBE FROM '{path.as_posix()}'").fetchall()}
        assert not names & banned, path
    for module in ("models.py", "tune.py", "compare.py", "simulate.py", "features.py"):
        code = (Path(models.__file__).parent / module).read_text(encoding="utf-8")
        assert "raw.parquet" not in code and "Is Account Takeover" not in code
        assert "Is Attack IP" not in code


# --- same result every time, and safe files ---

@pytest.mark.parametrize("kind", ["forest", "xgboost"])
def test_same_seed_gives_the_same_predictions(kind):
    X, _ = rows(seed=9)
    assert np.array_equal(fitted(kind).score(X), fitted(kind).score(X))


@pytest.mark.parametrize("kind", ["forest", "xgboost"])
def test_each_score_belongs_to_its_own_row(kind, monkeypatch):
    model, (X, _) = fitted(kind), rows(seed=9)
    monkeypatch.setattr(models, "CHUNK", 37)
    alone = np.concatenate([model.score(X[i:i + 1]) for i in range(len(X))])
    assert np.array_equal(model.score(X), alone)


@pytest.mark.parametrize("kind", ["forest", "xgboost"])
def test_saved_model_scores_the_same_after_loading(kind, tmp_path):
    model, (X, _) = fitted(kind), rows(seed=9)
    saved = models.save(model, tmp_path, "m")
    assert saved["file"] == {"forest": "m.joblib", "xgboost": "m.json"}[kind]
    assert np.array_equal(models.load(saved, tmp_path).score(X), model.score(X))


@pytest.mark.parametrize("kind", ["forest", "xgboost"])
def test_a_changed_file_is_refused_before_it_is_opened(kind, tmp_path, monkeypatch):
    saved = models.save(fitted(kind), tmp_path, "m")
    path = tmp_path / saved["file"]
    path.write_bytes(path.read_bytes() + b" ")
    monkeypatch.setattr(models.joblib, "load", lambda _: pytest.fail("opened an unchecked file"))
    with pytest.raises(SystemExit, match="hash"):
        models.load(saved, tmp_path)


@pytest.mark.parametrize("kind", ["forest", "xgboost"])
def test_higher_means_more_suspicious(kind):
    rng = np.random.default_rng(1)
    X = rng.normal(0, 0.1, (500, 12)).astype(np.float32)
    odd = np.full((25, 12), 3, np.float32)
    y = np.r_[np.zeros(500), np.ones(25)]
    model = models.fit(kind, SMALL[kind], np.r_[X, odd], y, dict.fromkeys(models.INPUTS, 0.0))
    assert model.score(odd).min() > np.quantile(model.score(X), 0.95)
