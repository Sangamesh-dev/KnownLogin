import pytest

from knownlogin import decide


def duel(average=0.06, low=0.05, worse=0.0, takeovers=(6, 6), rates=(0.0488, 0.0488)):
    """A made-up challenger that is `worse` than its opponent on type B only."""
    kinds = {k: (0.5, 0.5) for k in "ACD"} | {"B": (0.5 - worse, 0.5)}
    return {"rates": rates, "difference": {"rate": average, "interval": (low, 0.09)},
            "by_kind": kinds, "takeovers": takeovers}


def passed(conditions):
    return {c["condition"]: c["pass"] for c in conditions}


def test_all_conditions_hold():
    assert all(passed(decide.against_rules(duel())).values())
    assert len(decide.against_rules(duel())) == 4
    assert len(decide.against_freeman(duel(average=0.02, low=0.01))) == 3


@pytest.mark.parametrize("change, broken", [
    ({"average": 0.049}, "average"), ({"low": 0.0}, "average"), ({"low": -0.01}, "average"),
    ({"worse": 0.021}, "hidden loss"), ({"takeovers": (5, 6)}, "real takeovers"),
    ({"rates": (0.0489, 0.0488)}, "challenge rate"),
])
def test_each_condition_can_fail_alone_against_the_rules(change, broken):
    failed = [name for name, ok in passed(decide.against_rules(duel(**change))).items() if not ok]
    assert failed == [broken]


def test_limits_themselves_pass():
    assert decide.qualifies(decide.against_rules(duel(average=0.05, low=0.0001, worse=0.02)))
    # 0.40 - 0.35 is a little less than 0.05 in floating point.
    assert decide.qualifies(decide.against_rules(duel(average=0.40 - 0.35)))
    assert decide.qualifies(decide.against_freeman(duel(average=0.02)))


def test_tied_scores_only_ever_hurt_the_challenger():
    far_below = decide.against_rules(duel(rates=(0.0454, 0.0488)))
    assert decide.qualifies(far_below)
    assert "0.34 points below" in far_below[0]["measured"]


def test_freeman_needs_only_2_points_from_ml_but_the_rules_need_5():
    assert decide.qualifies(decide.against_freeman(duel(average=0.03)))
    assert not decide.qualifies(decide.against_rules(duel(average=0.03)))
    assert not decide.qualifies(decide.against_freeman(duel(average=0.019)))


GOOD, BAD = duel(), duel(average=0.0)


@pytest.mark.parametrize("ml_rules, ml_freeman, freeman_rules, live", [
    (GOOD, GOOD, GOOD, "ml"), (GOOD, GOOD, BAD, "ml"),
    (GOOD, BAD, GOOD, "freeman"), (BAD, GOOD, GOOD, "freeman"), (BAD, BAD, GOOD, "freeman"),
    (GOOD, BAD, BAD, "rules"), (BAD, GOOD, BAD, "rules"), (BAD, BAD, BAD, "rules"),
])
def test_what_goes_live(ml_rules, ml_freeman, freeman_rules, live):
    assert decide.decide(ml_rules, ml_freeman, freeman_rules)["goes_live"] == live
