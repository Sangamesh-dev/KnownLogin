from datetime import timedelta

import pytest

from knownlogin import audit, features, final, walkforward
from test_features import CUTOFFS, write_events
from test_simulate import VALIDATION_START, crowd

START, END = "2020-08-12 00:00:00", "2020-09-12 00:00:00"
LAST = "2020-10-01 00:00:00"
LOCKED = {"models": {"forest": {"settings": {"trees": 10, "logins_per_tree": 64, "input_share": 1.0}},
                     "xgboost": {"settings": {"depth": 2, "trees": 5, "attack_weight": "balanced"}}}}


def prepare(folder, rows):
    folder.mkdir()
    con = audit.connect(folder / "spill")
    write_events(con, rows, folder / "events.parquet")
    features.build(con, folder / "events.parquet", folder / "features", CUTOFFS)
    return con


@pytest.fixture(scope="module")
def two_months(tmp_path_factory):
    folder = tmp_path_factory.mktemp("walk") / "w"
    with prepare(folder, crowd(users=300)) as con:
        fakes = final.invented_takeovers(con, folder, START, LAST)
        result = walkforward.run(con, folder, folder / "months", LOCKED, fakes, (START, END, LAST))
    return folder, result, fakes


def test_training_uses_nothing_from_the_month_or_later(two_months):
    folder, _, _ = two_months
    with audit.connect(folder / "spill") as con:
        for start in (START, END):
            sim = (folder / "months" / start[:7] / "sim/attacks.parquet").as_posix()
            events = (folder / "events.parquet").as_posix()
            attacks, late, late_donors = con.execute(f"""
                SELECT count(*), count(*) FILTER (a.ts >= TIMESTAMP '{start}'),
                       count(*) FILTER (d.ts >= TIMESTAMP '{start}')
                FROM '{sim}' a LEFT JOIN '{events}' d ON d.row_id = a.donor_row_id""").fetchone()
            assert attacks > 0 and late == 0 and late_donors == 0


def test_changing_the_month_itself_changes_no_model_or_threshold(two_months, tmp_path):
    _, before, _ = two_months
    rows = crowd(users=300)
    start = VALIDATION_START.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    changed = [r | {"country": "ZZ", "ip": "6.6.6.6"} if r["ts"] >= start else r for r in rows]
    with prepare(tmp_path / "w", changed) as con:
        after = walkforward.run(con, tmp_path / "w", tmp_path / "m", LOCKED, [], (START, END))
    for method in final.METHODS:
        old, new = (r["months"][START[:7]][method] for r in (before, after))
        assert old["cutoff"] == new["cutoff"] and old["earlier_data"] == new["earlier_data"]
    assert before["months"][START[:7]]["rules"]["month"] != after["months"][START[:7]]["rules"]["month"]


def test_every_threshold_stays_within_5_percent_of_earlier_logins(two_months):
    for month in two_months[1]["months"].values():
        assert all(m["earlier_data"]["overall"] <= 0.05 for m in month.values())


def test_pooled_counts_add_up(two_months):
    _, result, fakes = two_months
    for method, pooled in result["pooled"].items():
        months = [m[method]["real_takeovers"]["all"] for m in result["months"].values()]
        assert pooled["all"]["of"] == len(fakes) == sum(m["of"] for m in months)
        assert pooled["all"]["caught"] == sum(m["caught"] for m in months)


def test_months_and_counts_are_the_ones_in_the_evaluation_plan():
    plan = open("docs/evaluation-plan.md", encoding="utf-8").read()
    names = ["June", "July", "August", "September", "October", "November"]
    for (known, everyone), name in zip(walkforward.EXPECTED.values(), names, strict=True):
        assert f"| {name} | 1 {name} | {known} | {everyone} |" in plan
    assert tuple(map(sum, zip(*walkforward.EXPECTED.values()))) == (60, 81)
    assert walkforward.MONTHS[-1] == audit.DATA_END[:10]


def test_changed_code_after_the_final_test_stops_the_walk_forward(tmp_path, monkeypatch):
    (tmp_path / "test").mkdir()
    (tmp_path / "test/final.json").write_text('{"locked_commit": "abc"}', encoding="utf-8")
    monkeypatch.setattr(walkforward, "PROCESSED", tmp_path)
    monkeypatch.setattr(walkforward, "connect", lambda: audit.connect(tmp_path / "spill"))
    monkeypatch.setattr(final, "locked_commit", lambda: "another")
    monkeypatch.setattr(final, "real_takeovers", lambda *_: pytest.fail("labels were read"))
    monkeypatch.setattr("sys.argv", ["walkforward"])
    with pytest.raises(SystemExit, match="changed after the final test"):
        walkforward.main()
