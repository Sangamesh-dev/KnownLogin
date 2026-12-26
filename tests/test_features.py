"""Feature tests. slow_features is a plain Python copy of the rules, used to check the SQL."""

import random
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from knownlogin import audit, features, split

CUTOFFS = split.load_split()
TEST_START = datetime.fromisoformat(CUTOFFS["test_start"])
REAL_SAMPLE = Path("data/processed/sample/events.parquet")
REAL_FULL = Path("data/processed/full/events.parquet")
BASE = datetime(2020, 3, 2, 9, 0)
COLUMNS = list(audit.EVENT_COLUMNS)


def event(row_id, ts=BASE, user=1, ok=True, ip="1.1.1.1", country="NO", asn=100,
          device="mobile", os="iOS 13.4", browser="Safari 13.0"):
    return dict(zip(COLUMNS, [row_id, user, ts, ok, ip, country, asn, device, os, browser]))


def write_events(con, events, target):
    con.execute("""CREATE OR REPLACE TABLE e (row_id BIGINT, user_id BIGINT, ts TIMESTAMP,
                   success BOOLEAN, ip VARCHAR, country VARCHAR, asn BIGINT, device VARCHAR,
                   os VARCHAR, browser VARCHAR)""")
    con.executemany(f"INSERT INTO e VALUES ({', '.join('?' * len(COLUMNS))})",
                    [list(e.values()) for e in events])
    con.execute(f"COPY e TO '{target.as_posix()}' (FORMAT parquet)")


def build(tmp_path, events, name="run"):
    """Run the fast version and return {row_id: {feature: value}}."""
    folder = tmp_path / name
    folder.mkdir()
    with audit.connect(tmp_path / "spill") as con:
        write_events(con, events, folder / "events.parquet")
        return fast_features(con, folder / "events.parquet", folder / "features")


def fast_features(con, source, out):
    features.build(con, source, out, CUTOFFS)
    rows = audit.fetch_dicts(con, f"FROM '{out.as_posix()}/*.parquet'")
    return {row["row_id"]: {name: row[name] for name in features.FEATURE_COLUMNS} for row in rows}


def known(value):
    """The value, or None if the dataset does not really know it."""
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in ("", "-", "other") or text.lower().startswith("unknown"):
        return None
    return text


def family(value):
    """'Chrome Mobile 46.0.2490' becomes 'Chrome Mobile'."""
    words = (value or "").split()
    kept = words[:1]
    for word in words[1:]:
        if word[0].isdigit():
            break
        kept.append(word)
    return known(" ".join(kept))


def clean(e):
    unparsed = e["device"] is None or not e["device"].strip()
    return {
        "ts": e["ts"], "ok": e["success"], "row_id": e["row_id"], "block": e["ts"].hour // 6,
        "ip": known(e["ip"]), "country": known(e["country"]), "asn": known(e["asn"]),
        "device": known(e["device"]),
        "os": None if unparsed else family(e["os"]),
        "browser": None if unparsed else family(e["browser"]),
    }


def slow_features(events):
    """For each successful login before the test period, loop over that user's earlier logins."""
    by_user = defaultdict(list)
    for e in events:
        by_user[e["user_id"]].append(clean(e))

    result = {}
    for logins in by_user.values():
        for now in logins:
            if not now["ok"] or now["ts"] >= TEST_START:
                continue
            earlier = [e for e in logins if e["ts"] < now["ts"]]
            good = [e for e in earlier if e["ok"]]
            fail_times = [e["ts"] for e in earlier if not e["ok"]]

            def share(column):
                seen = [e[column] for e in good if e[column] is not None]
                if now[column] is None or not seen:
                    return None
                return seen.count(now[column]) / len(seen)

            def is_new(column):
                fraction = share(column)
                return None if fraction is None else int(fraction == 0)

            since = None
            if good:
                gap = now["ts"] - max(e["ts"] for e in good)
                since = gap / timedelta(microseconds=1) / 3_600_000_000
            result[now["row_id"]] = {
                "new_ip": is_new("ip"),
                "new_device_type": is_new("device"),
                "new_os": is_new("os"),
                "country_share": share("country"),
                "asn_share": share("asn"),
                "browser_share": share("browser"),
                "hour_share": share("block"),
                "hours_since_last_success": since,
                "fails_1h": sum(t >= now["ts"] - timedelta(hours=1) for t in fail_times),
                "fails_24h": sum(t >= now["ts"] - timedelta(hours=24) for t in fail_times),
                "prior_successes": len(good),
                "no_history": int(not good),
            }
    return result


def random_events(seed, n=1500, users=25):
    """Messy logins: shared timestamps, failures, missing values and rows in the test period."""
    rng = random.Random(seed)
    start = TEST_START - timedelta(days=20)
    return [event(
        i, user=rng.randrange(users), ok=rng.random() < 0.6,
        ts=start + timedelta(minutes=30 * rng.randrange(1100)),
        ip=rng.choice(["1.1.1.1", "2.2.2.2", "3.3.3.3", None]),
        country=rng.choice(["NO", "NO", "SE", "US", "-", None]),
        asn=rng.choice([100, 100, 200, 500001, None]),
        device=rng.choice(["mobile", "desktop", "unknown", "", None]),
        os=rng.choice(["iOS 13.4", "iOS 14.0", "Windows 10", "Other ", "134"]),
        browser=rng.choice(["Chrome 70.0", "Chrome Mobile 70.0", "Firefox 20.0.0.1618",
                            "Other 1.0", "Unknown Mac OS X 11_6_3 Browser", " 134 Browser 1.0"]),
    ) for i in range(n)]


# --- history rules ---

@pytest.mark.parametrize("seed", [1, 2])
def test_changing_or_deleting_future_logins_never_changes_earlier_rows(tmp_path, seed):
    events = random_events(seed)
    now = TEST_START - timedelta(days=8)
    past = [e for e in events if e["ts"] <= now]
    changed = [e if e["ts"] <= now else
               {**e, "ip": "9.9.9.9", "country": "BR", "device": "tablet", "success": not e["success"]}
               for e in events]
    past_ids = {e["row_id"] for e in past}
    original, after_change, after_delete = (
        {i: row for i, row in build(tmp_path, rows, name).items() if i in past_ids}
        for rows, name in ((events, "original"), (changed, "changed"), (past, "deleted")))
    assert len(original) > 200
    assert original == after_change == after_delete


def test_same_timestamp_rows_cannot_see_each_other(tmp_path):
    rows = build(tmp_path, [
        event(0),
        event(1, ts=BASE + timedelta(hours=1), ip="2.2.2.2"),
        event(2, ts=BASE + timedelta(hours=1), ip="2.2.2.2"),
        event(3, ts=BASE + timedelta(hours=1), ok=False),
    ])
    for row_id in (1, 2):
        assert rows[row_id]["new_ip"] == 1
        assert rows[row_id]["prior_successes"] == 1
        assert rows[row_id]["fails_1h"] == 0


def test_first_login_gets_the_no_history_values(tmp_path):
    # An earlier failure is not history, but it still counts as a failure.
    rows = build(tmp_path, [event(0, ts=BASE - timedelta(minutes=5), ok=False), event(1)])
    assert rows == {1: {
        "new_ip": None, "new_device_type": None, "new_os": None, "country_share": None,
        "asn_share": None, "browser_share": None, "hour_share": None,
        "hours_since_last_success": None, "fails_1h": 1, "fails_24h": 1,
        "prior_successes": 0, "no_history": 1,
    }}


def test_failed_logins_do_not_make_an_ip_known(tmp_path):
    rows = build(tmp_path, [event(0), event(1, ts=BASE + timedelta(hours=1), ip="2.2.2.2", ok=False),
                            event(2, ts=BASE + timedelta(hours=2), ip="2.2.2.2")])
    assert rows[2]["new_ip"] == 1


def test_failure_windows_include_their_edges(tmp_path):
    now = BASE + timedelta(days=2)
    gaps = [timedelta(hours=1), timedelta(hours=1, milliseconds=1), timedelta(hours=24),
            timedelta(hours=24, milliseconds=1)]
    failures = [event(i, ts=now - gap, ok=False) for i, gap in enumerate(gaps)]
    row = build(tmp_path, [*failures, event(9, ts=now)])[9]
    assert (row["fails_1h"], row["fails_24h"]) == (1, 3)


def test_version_updates_are_not_new_software(tmp_path):
    rows = build(tmp_path, [event(0), event(1, ts=BASE + timedelta(hours=1), os="iOS 14.0",
                                            browser="Safari 14.1.2")])
    assert rows[1]["new_os"] == 0
    assert rows[1]["browser_share"] == 1


# --- unknown values ---

@pytest.mark.parametrize("column, value, feature", [
    ("device", "", "new_device_type"), ("device", None, "new_device_type"),
    ("device", "unknown", "new_device_type"),
    ("os", None, "new_os"), ("os", "", "new_os"), ("os", "Other ", "new_os"),
    ("browser", None, "browser_share"), ("browser", "Other 1.0.0.31", "browser_share"),
    ("browser", "Unknown Mac OS X 11_6_3 Browser", "browser_share"),
    ("country", None, "country_share"), ("country", "-", "country_share"),
    ("asn", None, "asn_share"), ("ip", None, "new_ip"),
])
def test_unknown_is_never_new(tmp_path, column, value, feature):
    later = event(1, ts=BASE + timedelta(hours=1), **{column: value})
    assert build(tmp_path, [event(0), later], "now")[1][feature] is None
    # Nor does an unknown value in the history make a known one look new.
    first = event(0, **{column: value})
    assert build(tmp_path, [first, event(1, ts=BASE + timedelta(hours=1))], "before")[1][feature] is None


def test_unparsed_agent_makes_os_and_browser_unknown(tmp_path):
    odd = event(1, ts=BASE + timedelta(hours=1), device="", os="134", browser=" 134 Browser 1.0")
    row = build(tmp_path, [event(0), odd])[1]
    assert row["new_os"] is None and row["browser_share"] is None


# --- what the table contains ---

def test_banned_columns_never_reach_the_inputs(tmp_path):
    banned = {"is account takeover", "is attack ip", "user id", "ip address", "round-trip time [ms]",
              "region", "city", "index", "row_id", "user_id", "ip", "rtt", "ts", "period"}
    assert not banned & {name.lower() for name in features.FEATURE_COLUMNS}
    assert len(features.FEATURE_COLUMNS) == 12
    build(tmp_path, [event(0)])
    with audit.connect(tmp_path / "spill") as con:
        table = con.execute(f"FROM '{(tmp_path / 'run/features').as_posix()}/*.parquet'").description
    assert [c[0] for c in table] == ["row_id", "period", *features.FEATURE_COLUMNS]


def test_only_successful_logins_before_the_test_period_are_built(tmp_path):
    rows = build(tmp_path, [
        event(0), event(1, ok=False),
        event(2, ts=TEST_START - timedelta(milliseconds=1)),
        event(3, ts=TEST_START),
    ])
    assert set(rows) == {0, 2}


# --- the fast version equals the slow one ---

@pytest.mark.parametrize("seed", [10, 11, 12])
def test_fast_matches_slow_on_random_logins(tmp_path, seed):
    events = random_events(seed)
    assert build(tmp_path, events) == slow_features(events)


def test_fast_matches_slow_with_many_failures_and_few_successes(tmp_path):
    rng = random.Random(5)
    events = [event(i, ts=BASE + timedelta(seconds=rng.randrange(3 * 86400)), ok=False)
              for i in range(5000)]
    events += [event(5000 + i, ts=BASE + timedelta(hours=20 * i + 10)) for i in range(4)]
    result = build(tmp_path, events)
    assert result == slow_features(events)
    assert result[5003]["fails_24h"] > 1000


@pytest.mark.skipif(not REAL_SAMPLE.exists(), reason="run python -m knownlogin.audit --sample first")
def test_fast_matches_slow_on_the_real_sample(tmp_path):
    with audit.connect(tmp_path / "spill") as con:
        events = audit.fetch_dicts(con, f"FROM '{REAL_SAMPLE.as_posix()}'")
        fast = fast_features(con, REAL_SAMPLE, tmp_path / "features")
    assert len(fast) > 50_000
    assert fast == slow_features(events)


@pytest.mark.skipif(not REAL_FULL.exists(), reason="run python -m knownlogin.audit first")
def test_fast_matches_slow_on_the_real_account_with_most_failures(tmp_path):
    source = tmp_path / "account.parquet"
    with audit.connect(tmp_path / "spill") as con:
        con.execute(f"""
            COPY (SELECT e.* FROM '{REAL_FULL.as_posix()}' e
                  JOIN (SELECT user_id FROM '{REAL_FULL.as_posix()}' GROUP BY 1
                        ORDER BY count(*) FILTER (NOT success) DESC LIMIT 1) USING (user_id)
                  WHERE ts < TIMESTAMP '{CUTOFFS["test_start"]}')
            TO '{source.as_posix()}' (FORMAT parquet)""")
        fast = fast_features(con, source, tmp_path / "features")
        good = audit.fetch_dicts(con, f"FROM '{source.as_posix()}' WHERE success")
        # Millions of failures: read them in batches and keep those within 24 hours of a success.
        near, failures = [], 0
        reader = con.execute(f"SELECT ts FROM '{source.as_posix()}' WHERE NOT success")
        while batch := reader.fetchmany(200_000):
            failures += len(batch)
            near += [ts for (ts,) in batch
                     if any(g["ts"] - timedelta(hours=24) <= ts < g["ts"] for g in good)]
    events = good + [event(-1 - i, ts=ts, ok=False, user=good[0]["user_id"])
                     for i, ts in enumerate(near)]
    assert failures > 1_000_000 and 0 < len(good) < 50
    assert fast == slow_features(events)
