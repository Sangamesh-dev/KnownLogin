import json
import subprocess
from datetime import timedelta

import numpy as np
import pytest

from knownlogin import audit, compare, features, final, freeman, models, rules, simulate, tune
from test_features import CUTOFFS
from test_simulate import VALIDATION_START, World, crowd

# The invented crowd in the real order: train, then validation, then the period to judge.
PAST = {"validation_start": str(VALIDATION_START - timedelta(days=12)),
        "test_start": str(VALIDATION_START), "sha256": "invented"}
JUDGED = {"validation_start": str(VALIDATION_START), "test_start": CUTOFFS["test_start"]}
POOLS = {"train": 0, "validation": 2}


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    """A crowd, small locked models, and the finished run."""
    root = tmp_path_factory.mktemp("final")
    patch = pytest.MonkeyPatch()
    patch.setattr(tune, "SETTINGS", {
        "forest": [{"trees": 10, "logins_per_tree": 64, "input_share": 1.0}],
        "xgboost": [{"depth": 2, "trees": 5, "attack_weight": 1}]})
    patch.setattr(tune, "AUC_RANGE", (0, 1))
    made = World(root / "full", crowd(users=300))
    with audit.connect(root / "spill") as con:
        final.link(root / "full/events.parquet", root / "past/events.parquet")
        features.build(con, root / "past/events.parquet", root / "past/features", PAST)
        simulate.build(con, root / "past", PAST)
        locked = tune.run(con, root / "past", root / "models", PAST)
        fakes = final.invented_takeovers(con, root / "full", *JUDGED.values())
        result = final.run(con, root / "past", root / "work", root / "models", locked, PAST,
                           JUDGED, POOLS, fakes)
    patch.undo()
    return {"root": root, "world": made, "locked": locked, "result": result, "fakes": fakes}


def test_victims_come_from_the_reserved_pool_only(setup):
    with audit.connect(setup["root"] / "spill") as con:
        pools = con.execute(f"""SELECT DISTINCT hash(user_id) % 3 FROM
            '{(setup["root"] / "work/sim/attacks.parquet").as_posix()}'
            WHERE period = 'validation'""").fetchall()
        used = con.execute(f"""SELECT count(*) FROM
            '{(setup["root"] / "work/sim/attacks.parquet").as_posix()}' a JOIN
            '{(setup["root"] / "past/sim/attacks.parquet").as_posix()}' b USING (user_id)
            WHERE a.period = 'validation'""").fetchone()[0]
    assert pools == [(2,)] and used == 0


def test_all_methods_are_judged_with_locked_train_cutoffs(setup):
    table, locked = setup["result"]["methods"], setup["locked"]
    assert {m: table[m]["cutoff"] for m in final.METHODS} == locked["train_cutoffs"]
    budget = table["rules"]["validation"]["challenged"]
    for m in final.METHODS[1:]:
        assert table[f"{m}: comparison only"]["validation"]["challenged"] <= budget
    second = setup["result"]["ml_against_freeman"]
    assert (second[locked["chosen_model"]]["validation"]["challenged"]
            <= second["freeman"]["validation"]["challenged"])
    assert second["freeman"]["difference_from_rules_abc"]["rate"] == 0


def test_freeman_knows_only_the_train_period(setup, tmp_path):
    events = setup["root"] / "full/events.parquet"
    with audit.connect(tmp_path) as con:
        freeman.score(con, events, JUDGED, freeman.fit(con, events, PAST), "mine")
        (expected,) = con.execute(f"""
            SELECT count(*) FROM mine JOIN '{events.as_posix()}' USING (row_id)
            WHERE ts >= TIMESTAMP '{JUDGED["validation_start"]}' AND freeman >= ?""",
            [setup["locked"]["train_cutoffs"]["freeman"]]).fetchone()
    assert setup["result"]["methods"]["freeman"]["validation"]["challenged"] == expected > 0


def test_real_takeovers_are_counted_twice_and_first_logins_are_never_caught(setup):
    for setting in setup["result"]["methods"].values():
        both = setting["real_takeovers"]
        assert both["with_history"]["of"] == 11 and both["all"]["of"] == 16
        assert both["with_history"]["caught"] == both["all"]["caught"]


def test_caught_takeovers_match_a_plain_count(tmp_path):
    with audit.connect(tmp_path) as con:
        con.execute("""CREATE TEMP TABLE logins AS SELECT * FROM (VALUES
            (1, 'validation', 0, 50), (2, 'validation', 0, 10), (3, 'validation', 1, 0),
            (4, 'validation', 0, 99), (5, 'train', 0, 99)) t(row_id, period, no_history, rules)""")
        result = final.count_caught(con, "rules", 45, [1, 2, 3, 5])
    assert (result["with_history"]["caught"], result["with_history"]["of"]) == (1, 2)
    assert (result["all"]["caught"], result["all"]["of"]) == (1, 3)
    assert result["all"]["interval"] == compare.wilson(1, 3)


def test_later_logins_do_not_change_earlier_features(setup, tmp_path):
    work = setup["root"] / "work/features"
    with audit.connect(tmp_path) as con:
        assert final.changed_features(con, setup["root"] / "past/features", work) == 0
        first = sorted(work.iterdir())[0]
        con.execute(f"CREATE TABLE t AS FROM '{first.as_posix()}'")
        con.execute("UPDATE t SET fails_1h = 7 WHERE row_id = (SELECT min(row_id) FROM t)")
        other = tmp_path / "changed"
        final.link(work, other)
        (other / first.name).unlink()
        con.execute(f"COPY t TO '{(other / first.name).as_posix()}' (FORMAT parquet)")
        assert final.changed_features(con, setup["root"] / "past/features", other) == 1


def test_a_failed_fingerprint_check_stops_the_run(setup, tmp_path, monkeypatch):
    bad = {"feature_mismatches": 1, "rate_ok": True}
    monkeypatch.setattr(final.simulate, "check", lambda *a, **k: {"validation": bad})
    with audit.connect(tmp_path) as con, pytest.raises(SystemExit, match="simulator"):
        final.run(con, setup["root"] / "past", tmp_path / "work", setup["root"] / "models",
                  setup["locked"], PAST, JUDGED, POOLS, [])


def test_the_test_stays_closed_while_locked_files_are_uncommitted(monkeypatch):
    def fake(words, **_):
        return subprocess.CompletedProcess(words, 0, " M src/knownlogin/tune.py\n", "")
    monkeypatch.setattr(final.subprocess, "run", fake)
    with pytest.raises(SystemExit, match="commit these files"):
        final.locked_commit()


@pytest.mark.parametrize("method", final.METHODS)
def test_the_live_method_can_be_loaded_again(setup, tmp_path, method):
    root, locked = setup["root"], setup["locked"]
    with audit.connect(tmp_path / "spill") as con:
        final.save_live(con, method, locked, root / "models", root / "full/events.parquet",
                        PAST, "abc", tmp_path / "live")
        live = json.loads((tmp_path / "live/live.json").read_text(encoding="utf-8"))
        file = tmp_path / "live" / live["file"]
        assert live["threshold"] == locked["train_cutoffs"][method]
        assert live["sha256"] == models.file_hash(file) and live["version"] == "1.0.0"
        assert PAST["validation_start"] in live["threshold_from"]
        if method in ("forest", "xgboost"):
            X = np.random.default_rng(0).random((50, 12), dtype=np.float32)
            before = models.load(locked["models"][method], root / "models").score(X)
            assert np.array_equal(models.load(live, tmp_path / "live").score(X), before)
        elif method == "freeman":
            content = json.loads(file.read_text(encoding="utf-8"))
            train = [r for r in setup["world"].rows.values()
                     if r["success"] and str(r["ts"]) < PAST["validation_start"]]
            assert content["train_logins"] == len(train)
            assert content["counts"]["country"]["NO"] == sum(r["country"] == "NO" for r in train)
        else:
            content = json.loads(file.read_text(encoding="utf-8"))["rules"]
            assert [(r["code"], r["weight"]) for r in content] == [r[:2] for r in rules.RULES]
