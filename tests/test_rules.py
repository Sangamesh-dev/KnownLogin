import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from knownlogin import audit, rules

FAMILIAR = {"new_ip": 0, "new_device_type": 0, "new_os": 0, "country_share": 1.0, "asn_share": 1.0,
            "browser_share": 1.0, "hour_share": 1.0, "hours_since_last_success": 5.0, "fails_1h": 0,
            "fails_24h": 0, "prior_successes": 20, "no_history": 0}
NO_HISTORY = {name: None for name in FAMILIAR} | {"fails_1h": 0, "fails_24h": 0,
                                                  "prior_successes": 0, "no_history": 1}


def score(con, tmp_path, rows):
    """rows: (period, user_id, features). Returns the scored table as a list of dicts."""
    con.execute("""CREATE OR REPLACE TABLE f (row_id BIGINT, period VARCHAR, new_ip INT,
        new_device_type INT, new_os INT, country_share DOUBLE, asn_share DOUBLE,
        browser_share DOUBLE, hour_share DOUBLE, hours_since_last_success DOUBLE, fails_1h BIGINT,
        fails_24h BIGINT, prior_successes BIGINT, no_history INT)""")
    con.executemany(f"INSERT INTO f VALUES ({', '.join('?' * 14)})",
                    [[i, period, *values.values()] for i, (period, _, values) in enumerate(rows)])
    con.execute("CREATE OR REPLACE TABLE e (row_id BIGINT, user_id BIGINT, ts TIMESTAMP)")
    con.executemany("INSERT INTO e VALUES (?, ?, ?)",
                    [[i, user, datetime(2020, 3, 1) + timedelta(minutes=i)]
                     for i, (_, user, _) in enumerate(rows)])
    folder = tmp_path / "features"
    folder.mkdir(exist_ok=True)
    con.execute(f"COPY f TO '{folder.as_posix()}/group_00.parquet' (FORMAT parquet)")
    con.execute(f"COPY e TO '{tmp_path.as_posix()}/events.parquet' (FORMAT parquet)")
    rules.score(con, tmp_path / "features", tmp_path / "events.parquet")
    return audit.fetch_dicts(con, "FROM scored ORDER BY row_id")


@pytest.fixture
def con(tmp_path):
    with audit.connect(tmp_path / "spill") as connection:
        yield connection


@pytest.mark.parametrize("change, code, weight", [
    ({"country_share": 0.0}, "NEW_COUNTRY", 40),
    ({"fails_1h": 3}, "FAILED_BURST", 25),
    ({"fails_24h": 10}, "FAILED_BURST", 25),
    ({"new_device_type": 1}, "NEW_DEVICE_TYPE", 20),
    ({"asn_share": 0.0}, "NEW_NETWORK", 15),
    ({"new_os": 1}, "NEW_SOFTWARE", 15),
    ({"browser_share": 0.0}, "NEW_SOFTWARE", 15),
    ({"new_ip": 1}, "NEW_IP", 10),
    ({"hour_share": 0.04}, "UNUSUAL_HOUR", 5),
])
def test_each_rule_fires_alone_with_its_weight(con, tmp_path, change, code, weight):
    [row] = score(con, tmp_path, [("train", 1, FAMILIAR | change)])
    assert row["score"] == weight
    assert row["reasons"] == [code]


@pytest.mark.parametrize("change", [
    {}, {"fails_1h": 2, "fails_24h": 9}, {"hour_share": 0.0, "prior_successes": 9},
    {"new_ip": None, "new_device_type": None, "new_os": None, "country_share": None,
     "asn_share": None, "browser_share": None},   # unknown values
])
def test_familiar_or_unknown_logins_score_zero(con, tmp_path, change):
    [row] = score(con, tmp_path, [("train", 1, FAMILIAR | change)])
    assert (row["score"], row["reasons"]) == (0, [])


def test_first_login_can_only_fire_failed_burst(con, tmp_path):
    rows = score(con, tmp_path, [("train", 1, NO_HISTORY),
                                 ("train", 2, NO_HISTORY | {"fails_1h": 5})])
    assert [r["reasons"] for r in rows] == [[], ["FAILED_BURST"]]


def test_threshold_is_the_lowest_that_stays_at_or_under_the_limit(con, tmp_path):
    rows = [("train", i, FAMILIAR) for i in range(95)]
    rows += [("train", 200, FAMILIAR | {"country_share": 0.0})] * 2
    rows += [("train", 201, FAMILIAR | {"new_device_type": 1})] * 3
    # Validation must not matter, however many high scores it has.
    rows += [("validation", 202, FAMILIAR | {"country_share": 0.0})] * 500
    score(con, tmp_path, rows)
    assert rules.pick_threshold(con)["threshold"] == 20


def test_tied_scores_that_break_the_limit_are_left_out(con, tmp_path):
    rows = [("train", i, FAMILIAR) for i in range(94)]
    rows += [("train", 200, FAMILIAR | {"country_share": 0.0})] * 2
    rows += [("train", 201, FAMILIAR | {"new_device_type": 1})] * 4
    score(con, tmp_path, rows)
    picked = rules.pick_threshold(con)
    assert picked["threshold"] == 40
    assert picked["train_rate"] == 0.02
    assert picked["next_lower"] == {"threshold": 20, "train_rate": 0.06}


def test_rates_are_reported_overall_with_history_and_without_the_big_account(con, tmp_path):
    abroad = FAMILIAR | {"country_share": 0.0}
    rows = [("validation", 1, abroad)] * 2 + [("validation", 2 + i, NO_HISTORY) for i in range(4)]
    rows += [("validation", 50 + i, FAMILIAR) for i in range(4)]
    score(con, tmp_path, rows)
    result = rules.challenge_rates(con, 40, big_accounts=[1])["validation"]
    assert result["all_accounts"] == {
        "successful_logins": 10, "challenged": 2, "rate": 0.2,
        "with_history": 6, "with_history_challenged": 2, "with_history_rate": 2 / 6,
        "first_logins": 4, "first_logins_challenged": 0, "first_logins_rate": 0.0}
    assert result["without_big_accounts"]["successful_logins"] == 8
    assert result["without_big_accounts"]["rate"] == 0.0


def test_weights_match_the_threat_model():
    text = Path("docs/threat-model.md").read_text(encoding="utf-8")
    documented = {code: int(weight) for code, weight in
                  re.findall(r"^\| `([A-Z_]+)` \|[^|]+\| (\d+) \|", text, re.MULTILINE)}
    assert documented == {code: weight for code, weight, _, _ in rules.RULES}
