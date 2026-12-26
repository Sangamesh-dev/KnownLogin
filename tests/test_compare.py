import pytest

from knownlogin import audit, compare, rules
from test_features import CUTOFFS
from test_simulate import World, crowd, lonely_users


@pytest.fixture
def con(tmp_path):
    with audit.connect(tmp_path / "spill") as connection:
        yield connection


def table(con, name, rows):
    """rows: (period, no_history, rules, freeman, freeman_paper)"""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE {name} (period VARCHAR, no_history INT, rules DOUBLE,
                    freeman DOUBLE, freeman_paper DOUBLE)""")
    con.executemany(f"INSERT INTO {name} VALUES (?, ?, ?, ?, ?)", rows)


def test_cutoff_challenges_as_many_as_allowed_but_never_more(con):
    table(con, "logins", [("train", 0, 0, score, 0) for score in (9, 8, 7, 7, 7, 6, 5, 4, 3, 2)])
    assert compare.pick_cutoff(con, "freeman", "train", 2) == 8
    assert compare.pick_cutoff(con, "freeman", "train", 4) == 8    # the three 7s would make 5
    assert compare.pick_cutoff(con, "freeman", "train", 5) == 7


def test_cutoff_ignores_other_periods_and_first_logins(con):
    table(con, "logins", [("train", 0, 0, 5, 0), ("train", 0, 0, 4, 0), ("train", 1, 0, None, None),
                          ("validation", 0, 0, 99, 0)])
    assert compare.pick_cutoff(con, "freeman", "train", 1) == 5


def test_nothing_is_challenged_if_even_the_top_score_is_too_common(con):
    table(con, "logins", [("train", 0, 0, 5, 0)] * 3)
    cutoff = compare.pick_cutoff(con, "freeman", "train", 2)
    assert cutoff > 5


def test_rates_count_first_logins_as_not_challenged(con):
    table(con, "logins", [("validation", 0, 50, 0, 0), ("validation", 0, 10, 0, 0),
                          ("validation", 1, 0, None, None), ("validation", 1, 0, None, None)])
    assert compare.challenge_rate(con, "rules", 45, "validation") == {
        "challenged": 1, "overall": 0.25, "returning": 0.5}


def test_wilson_interval_matches_known_values():
    assert compare.wilson(6, 11) == pytest.approx((0.280, 0.787), abs=0.001)
    assert compare.wilson(0, 10)[0] == 0


def test_bootstrap_keeps_methods_paired():
    # Method two always catches exactly what method one does, plus one more victim in ten.
    one = [1.0 if i % 2 else 0.0 for i in range(500)]
    two = [1.0 if i % 2 or i % 10 == 0 else 0.0 for i in range(500)]
    means, differences = compare.bootstrap({"one": one, "two": two}, reference="one")
    assert means["one"][0] < 0.5 < means["one"][1]
    assert differences["one"] == (0, 0)
    assert 0.05 < differences["two"][0] < 0.1 < differences["two"][1] < 0.15
    assert compare.bootstrap({"one": one, "two": two}, reference="one") == (means, differences)


def test_full_comparison_on_the_invented_crowd(tmp_path):
    # Large enough that every lonely user in the validation pool becomes an incomplete victim.
    result = World(tmp_path / "w", crowd(users=300) + lonely_users(),
                   {"train": 60, "validation": 1000})
    with audit.connect(tmp_path / "spill") as con:
        report = compare.evaluate(con, tmp_path / "w", CUTOFFS)
        threshold = report["settings"]["rules"]["cutoff"]
        rules.score(con, tmp_path / "w/sim/features", tmp_path / "w/sim/events.parquet")
        scores = dict(con.execute("SELECT row_id, score FROM scored").fetchall())
    complete = [a for a in result.attacks if a["period"] == "validation" and a["complete"]]
    for kind in "ABCD":
        mine = [scores[a["attack_id"]] >= threshold for a in complete if a["kind"] == kind]
        measured = report["settings"]["rules"]["detection"][kind]
        assert (measured["caught"], measured["of"]) == (sum(mine), len(mine))
    assert report["complete_victims"] == len(mine)
    assert report["dropped_victims"] > 0
    assert report["unchanged_victims_with_a_different_score"] == 0

    settings = report["settings"]
    budget = settings["rules"]["train"]["challenged"]
    for method in ("freeman", "freeman_paper"):
        same_rate = settings[f"{method}: train cutoff, same rate"]
        assert same_rate["train"]["challenged"] <= budget
        assert same_rate["next_lower"]["train"]["challenged"] > budget
        assert (settings[f"{method}: comparison only"]["validation"]["challenged"]
                <= settings["rules"]["validation"]["challenged"])
    for setting in settings.values():
        # Random challenges catch the same share as the returning users they annoy.
        assert setting["random_would_catch"] == setting["validation"]["returning"]
    assert report["label"] == "simulated attacks, validation period"


def test_week_1_rules_are_unchanged():
    assert [(code, weight) for code, weight, _, _ in rules.RULES] == [
        ("NEW_COUNTRY", 40), ("FAILED_BURST", 25), ("NEW_DEVICE_TYPE", 20), ("NEW_NETWORK", 15),
        ("NEW_SOFTWARE", 15), ("NEW_IP", 10), ("UNUSUAL_HOUR", 5)]
    assert compare.RULES_THRESHOLD == 45
