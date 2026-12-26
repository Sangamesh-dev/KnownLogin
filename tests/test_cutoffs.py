import json
from pathlib import Path

import pytest

from knownlogin import audit, compare, cutoffs, rules
from test_simulate import World, crowd

SAVED = json.loads(cutoffs.TARGET.read_text(encoding="utf-8"))
LOCKED = json.loads(Path("configs/models.json").read_text(encoding="utf-8"))["validation"]["rules"]


def test_every_cutoff_is_measured_right_on_the_invented_crowd(tmp_path):
    world = World(tmp_path / "w", crowd(users=300), {"train": 60, "validation": 1000})
    with audit.connect(tmp_path / "spill") as con:
        cutoffs.load(con, tmp_path / "w")
        result = cutoffs.measure(con)
        attack_scores = dict(con.execute("SELECT row_id, score FROM scored").fetchall())
        rules.score(con, tmp_path / "w/features", tmp_path / "w/events.parquet")
        logins = con.execute("SELECT score, no_history FROM scored WHERE period = 'validation'").fetchall()
    attacks = [a for a in world.attacks if a["period"] == "validation" and a["complete"]]
    assert [one["cutoff"] for one in result["cutoffs"]] == sorted({s for s, first in logins if s and not first})
    assert len(result["cutoffs"]) > 3
    for one in result["cutoffs"]:
        hits = sum(score >= one["cutoff"] and not first for score, first in logins)
        returning = sum(not first for _, first in logins)
        assert (one["challenged"], one["overall"], one["returning"]) == (
            hits, pytest.approx(hits / len(logins)), pytest.approx(hits / returning))
        shares = {}
        for kind in cutoffs.KINDS:
            mine = [attack_scores[a["attack_id"]] >= one["cutoff"] for a in attacks if a["kind"] == kind]
            assert (one["simulated"][kind]["caught"], one["simulated"][kind]["of"]) == (sum(mine), len(mine))
            shares[kind] = sum(mine) / len(mine)
        average = one["average_abc"]
        assert average["rate"] == pytest.approx(sum(shares[k] for k in "ABC") / 3)
        assert average["interval"][0] <= average["rate"] <= average["interval"][1]


@pytest.mark.parametrize("name", ["features", "sim/attacks.parquet"])
def test_it_stops_if_test_period_logins_are_in_the_data(tmp_path, name):
    World(tmp_path / "w", crowd(users=100))
    path = tmp_path / "w" / name
    with audit.connect(tmp_path / "spill") as con:
        for file in path.glob("*.parquet") if path.is_dir() else [path]:
            con.execute(f"CREATE OR REPLACE TEMP TABLE rows AS FROM '{file.as_posix()}'")
            con.execute(f"""COPY (SELECT * REPLACE ('test' AS period) FROM rows)
                            TO '{file.as_posix()}' (FORMAT parquet)""")
        with pytest.raises(SystemExit, match="only train and validation"):
            cutoffs.load(con, tmp_path / "w")


def test_the_committed_numbers_match_the_week_3_lock():
    assert cutoffs.same_as_locked(SAVED, LOCKED)
    split = json.loads(Path("configs/split.json").read_text(encoding="utf-8"))
    assert (SAVED["split_sha256"], SAVED["until"]) == (split["sha256"], split["test_start"])
    assert SAVED["label"] == "measured on synthesized research data, validation period"
    assert SAVED["live_cutoff"] == compare.RULES_THRESHOLD == 45
    lower = next(one for one in SAVED["cutoffs"] if one["cutoff"] == 40)
    assert lower["challenged"] == LOCKED["next_lower"]["validation"]["challenged"]


def test_a_higher_cutoff_never_asks_more_or_catches_more():
    for low, high in zip(SAVED["cutoffs"], SAVED["cutoffs"][1:], strict=False):
        assert low["cutoff"] < high["cutoff"] and low["challenged"] > high["challenged"]
        assert low["average_abc"]["rate"] >= high["average_abc"]["rate"]


@pytest.mark.skipif(not Path("data/processed/full/sim/attacks.parquet").exists(), reason="needs the full data")
def test_the_script_gives_the_committed_numbers_again():
    with audit.connect() as con:
        cutoffs.load(con, audit.PROCESSED / "full")
        again = cutoffs.measure(con)
    assert json.loads(json.dumps(again)) == {key: SAVED[key] for key in again}
