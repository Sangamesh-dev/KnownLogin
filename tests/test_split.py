import json

import pytest

from knownlogin import audit, split
from test_audit import login, make_raw

APPROVED_SHA256 = "f2eb2b14b931c956eb2a349d0c62b44debbf72d0bd512c685a6b15276fb83a10"


def propose(tmp_path, rows, end=None):
    out = make_raw(tmp_path, rows)
    with audit.connect(tmp_path / "spill") as con:
        return split.propose(con, out / "raw.parquet", end)


def test_split_is_by_time_and_periods_cover_every_row_once(tmp_path):
    # Written newest first: the split must follow timestamps, not file order.
    rows = [login(f"2020-02-{day:02d} 10:00:00", user=day) for day in range(10, 0, -1)]
    result = propose(tmp_path, rows)
    assert result["cutoffs"] == {"validation_start": "2020-02-07 10:00:00.000",
                                 "test_start": "2020-02-09 10:00:00.000"}
    periods = result["periods"]
    assert [periods[p]["rows"] for p in ("train", "validation", "test")] == [6, 2, 2]
    assert periods["train"]["last_login"] < periods["validation"]["first_login"]
    assert periods["validation"]["last_login"] < periods["test"]["first_login"]


def test_rows_with_the_same_timestamp_stay_in_one_period(tmp_path):
    rows = [login("2020-02-01 10:00:00", user=i) for i in range(5)]
    rows += [login("2020-02-02 10:00:00", user=i) for i in range(3)]
    rows += [login("2020-02-03 10:00:00", user=i) for i in range(2)]
    periods = propose(tmp_path, rows)["periods"]
    assert [periods[p]["rows"] for p in split.PERIODS] == [5, 3, 2]


def test_takeover_counts_per_period_and_history_crosses_the_boundary(tmp_path):
    rows = [login(f"2020-02-{day:02d} 10:00:00", user=day) for day in range(1, 9)]
    rows += [login("2020-02-09 10:00:00", user=1, ato=True),   # history from train
             login("2020-02-10 10:00:00", user=99, ato=True)]  # no history
    test = propose(tmp_path, rows)["periods"]["test"]
    assert test["takeovers"] == 2
    assert test["successful_takeovers_with_history"] == 1


def test_accounts_over_one_percent_are_listed(tmp_path):
    rows = [login(f"2020-02-01 10:00:{i % 60:02d}", user=1) for i in range(3)]
    rows += [login(f"2020-02-02 {i // 60:02d}:{i % 60:02d}:00", user=1000 + i) for i in range(197)]
    heavy = propose(tmp_path, rows)["accounts_over_1_percent"]
    assert [(a["user_id"], a["rows"]) for a in heavy] == [(1, 3)]


def test_frozen_cutoffs_are_unchanged():
    frozen = split.load_split()
    assert frozen["validation_start"] == "2020-08-11 04:50:09.757"
    assert frozen["test_start"] == "2020-10-12 13:09:43.204"
    assert frozen["data_end"] == audit.DATA_END == "2020-12-01 00:00:00.000"
    assert frozen["sha256"] == APPROVED_SHA256
    assert split.split_hash(frozen) == APPROVED_SHA256


def test_edited_split_file_is_rejected(tmp_path):
    edited = json.loads(split.SPLIT_FILE.read_text(encoding="utf-8"))
    edited["test_start"] = "2020-10-13 00:00:00.000"
    path = tmp_path / "split.json"
    path.write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(SystemExit, match="changed"):
        split.load_split(path)


@pytest.mark.parametrize("ts, period", [
    ("2020-08-11 04:50:09.756", "train"),
    ("2020-08-11 04:50:09.757", "validation"),
    ("2020-10-12 13:09:43.203", "validation"),
    ("2020-10-12 13:09:43.204", "test"),
    ("2020-11-30 23:59:59.999", "test"),
])
def test_frozen_periods_do_not_overlap(ts, period):
    with audit.connect() as con:
        sql = split.period_sql(split.load_split(), f"TIMESTAMP '{ts}'")
        assert con.execute(f"SELECT {sql}").fetchone()[0] == period


def test_end_date_leaves_later_rows_out(tmp_path):
    rows = [login(f"2020-11-{day:02d} 10:00:00", user=day) for day in range(1, 11)]
    rows += [login("2020-12-01 00:00:00", user=50, ato=True)]
    result = propose(tmp_path, rows, end=audit.DATA_END)
    assert [result["periods"][p]["rows"] for p in split.PERIODS] == [6, 2, 2]
    assert result["periods"]["test"]["takeovers"] == 0
