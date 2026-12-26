import numpy as np
import pytest

from knownlogin import audit, models, tune
from test_features import CUTOFFS
from test_simulate import World, crowd


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tune") / "w"
    made = World(folder, crowd(users=300))
    made.folder = folder
    return made


def test_fingerprint_check_sees_a_planted_difference_but_not_a_random_one():
    rng = np.random.default_rng(5)
    X = rng.random((6000, 12), dtype=np.float32)
    users, victim = np.arange(6000) // 2, np.arange(6000) % 4 == 0
    assert 0.46 < tune.held_out_auc(X, victim, users)["auc"] < 0.54
    # Only the combination of two inputs differs. Each one alone looks the same.
    X[victim, 1] = np.where(X[victim, 0] > 0.5, X[victim, 1] / 2 + 0.5, X[victim, 1] / 2)
    result = tune.held_out_auc(X, victim, users)
    assert result["auc"] > 0.6
    assert set(list(result["gain"])[:2]) == {models.INPUTS[0], models.INPUTS[1]}


def test_held_out_users_are_on_neither_side_of_the_training_data():
    users = np.repeat(np.arange(500), 4)
    held_out = tune.held_out_users(users)
    assert not set(users[held_out]) & set(users[~held_out])
    assert 0.2 < held_out.mean() < 0.4


# --- settings search ---

def test_there_are_12_different_settings_per_model():
    for kind, tried in tune.SETTINGS.items():
        assert len(tried) == 12 == len({tuple(s.items()) for s in tried}), kind


def result(kind, average, name):
    return {"kind": kind, "name": name, "average_abc": average}


def test_best_average_wins_and_a_tie_goes_to_the_simpler_setting():
    tried = [result("forest", 0.3, "f0"), result("forest", 0.4, "f1"), result("forest", 0.4, "f2"),
             result("xgboost", 0.5, "x0"), result("xgboost", 0.2, "x1")]
    assert tune.best(tried, "forest")["name"] == "f1"
    assert tune.best(tried, "xgboost")["name"] == "x0"
    assert tune.better_model({"forest": tried[1], "xgboost": tried[3]}) == "xgboost"
    assert tune.better_model({"forest": tried[1], "xgboost": tried[4]}) == "forest"
    # The forest needs no simulated attacks, so it wins an exact tie.
    assert tune.better_model({"forest": tried[1], "xgboost": tried[1]}) == "forest"


def test_whole_search_on_the_invented_crowd(world, tmp_path, monkeypatch):
    monkeypatch.setattr(tune, "SETTINGS", {
        "forest": [{"trees": 10, "logins_per_tree": 64, "input_share": 1.0}] * 2,
        "xgboost": [{"depth": 2, "trees": 5, "attack_weight": w} for w in (1, "balanced")]})
    monkeypatch.setattr(tune, "AUC_RANGE", (0, 1))    # far too few users for a fair AUC
    runs = []
    for name in ("one", "two"):
        with audit.connect(tmp_path / "spill") as con:
            runs.append(tune.run(con, world.folder, tmp_path / name, CUTOFFS))
    assert runs[0] == runs[1]
    locked, budget = runs[0], runs[0]["validation"]["rules"]["validation"]["challenged"]
    assert len(locked["all_settings"]) == 4
    assert all(r["challenged"] <= budget for r in locked["all_settings"])
    assert locked["chosen_model"] in ("forest", "xgboost")
    assert set(locked["models"]) == {"forest", "xgboost"}
    for saved in locked["models"].values():
        assert models.load(saved, tmp_path / "one").inputs == models.INPUTS
    assert set(locked["recipe_checks"]) == {
        "as chosen", "trained on A only", "without new_ip", "without device and software",
        "trained on all normal logins"}
    train = {n: s["train"]["overall"] for n, s in locked["validation"].items() if "comparison" not in n}
    assert all(rate <= 0.05 for name, rate in train.items() if name != "rules"), train
    assert locked["train_cutoffs"]["rules"] == 45
