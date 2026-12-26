from datetime import datetime, timedelta
from math import exp

import pytest

from knownlogin import audit, freeman
from test_features import BASE, CUTOFFS, event, random_events, write_events

VALIDATION = datetime.fromisoformat(CUTOFFS["validation_start"]) + timedelta(days=1)


def score(tmp_path, events, name="events"):
    """Return {row_id: (main score, paper-smoothing score)}, or None for first logins."""
    source = tmp_path / f"{name}.parquet"
    with audit.connect(tmp_path / "spill") as con:
        write_events(con, events, source)
        freeman.score(con, source, CUTOFFS, freeman.fit(con, source, CUTOFFS), "result")
        rows = con.execute("SELECT row_id, freeman, freeman_paper FROM result").fetchall()
    return {i: None if a is None else (exp(a), exp(b)) for i, a, b in rows}


def small_world(**changes):
    """Train: user 1 logs in 3 times and user 2 once. Then user 1 logs in again."""
    train = [event(i, ts=BASE + timedelta(days=i)) for i in range(3)]
    train += [event(3, user=2, country="SE", asn=200, device="desktop", os="Windows 10",
                    browser="Chrome 80.0")]
    return train + [event(4, ts=VALIDATION, **changes)]


def test_worked_example_by_hand(tmp_path):
    # User 1 logs in from SE for the first time. Everything else is as usual.
    # Global: p(SE) = 1/5, p(each usual value) = 3/5. User: 3 earlier logins.
    # User term: (1 / 2 users) / (3 / 4 logins) = 2/3.
    main, paper = score(tmp_path, small_world(country="SE"))[4]
    # Main: SE = (1/5) / ((0 + 1/5) / 4) = 4. Usual values = (3/5) / ((3 + 3/5) / 4) = 2/3.
    assert main == pytest.approx(4 * (2 / 3) ** 4 * (2 / 3))
    # Paper's Eq. 8: SE = (1/5) / (1/4) = 4/5. Usual values = (3/5) / (3/4) = 4/5.
    assert paper == pytest.approx((4 / 5) ** 5 * (2 / 3))


@pytest.mark.parametrize("country", ["SE", "BR"])   # seen in train, never seen anywhere
def test_main_version_scores_any_new_value_as_earlier_logins_plus_one(tmp_path, country):
    usual = score(tmp_path, small_world(), "usual")[4][0]
    new = score(tmp_path, small_world(country=country), "new")[4][0]
    assert new / usual == pytest.approx(4 / (2 / 3))


def test_unknown_values_are_neutral(tmp_path):
    with_country = score(tmp_path, small_world(), "known")[4]
    without = score(tmp_path, small_world(country=None), "unknown")[4]
    assert with_country[0] / without[0] == pytest.approx(2 / 3)
    assert with_country[1] / without[1] == pytest.approx(4 / 5)


def test_first_login_has_no_score(tmp_path):
    result = score(tmp_path, small_world())
    assert result[0] is None and result[3] is None
    assert result[1] is not None


def test_ip_is_not_used(tmp_path):
    assert score(tmp_path, small_world(ip="1.1.1.1"), "a") == score(
        tmp_path, small_world(ip="99.99.99.99"), "b")


def test_later_logins_change_nothing_and_globals_come_from_train_only(tmp_path):
    events = random_events(7, n=600)
    # Give the table a train period: half the logins move to March.
    events = [e | {"ts": e["ts"] - timedelta(days=200)} if e["row_id"] % 2 else e for e in events]
    cut = VALIDATION + timedelta(days=45)
    kept = [e for e in events if e["ts"] <= cut]
    everything, without_later = score(tmp_path, events, "all"), score(tmp_path, kept, "kept")
    assert len(without_later) > 100
    assert {i: everything[i] for i in without_later} == without_later
