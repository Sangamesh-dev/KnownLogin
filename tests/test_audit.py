import csv
import zipfile

import pytest

from knownlogin import audit

HEADER = [name for name, _ in audit.CSV_COLUMNS]


def login(ts, user=1, ok=True, ato=False, ip="1.1.1.1", country="NO", asn=100,
          browser="Chrome 70.0", os="iOS 13.4", device="mobile"):
    """One CSV row without its index, which make_raw adds."""
    return [ts, user, "", ip, country, "-", "-", asn, "agent, with comma", browser, os, device,
            ok, False, ato]


def make_raw(tmp_path, rows):
    """Write rows to a zip like the real one and convert it. Returns the output folder."""
    csv_path = tmp_path / "source.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows([i, *row] for i, row in enumerate(rows))
    zip_path = tmp_path / "source.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        z.write(csv_path, audit.CSV_NAME)
    out = tmp_path / "out"
    with audit.connect(tmp_path / "spill") as con:
        audit.convert(con, zip_path, out)
    return out


def run(tmp_path, rows):
    out = make_raw(tmp_path, rows)
    with audit.connect(tmp_path / "spill") as con:
        return audit.audit(con, out / "raw.parquet")


def test_counts_missing_duplicates_and_shared_timestamps(tmp_path):
    result = run(tmp_path, [
        login("2020-02-03 10:00:00.001"),
        login("2020-02-03 10:00:00.001"),                  # exact duplicate
        login("2020-02-03 10:00:00.001", ip="2.2.2.2"),    # same user and time only
        login("2020-02-04 10:00:00.000", user=2, ok=False, device=""),
        login("2020-02-05 10:00:00.000", user=3, ip="10.0.0.5", asn=500000),
    ])
    assert result["rows"] == 5
    assert result["users"] == 3
    assert result["first_login"] == "2020-02-03 10:00:00.001"
    assert result["successful_logins"] == 4
    assert result["failed_logins"] == 1
    assert result["missing"]["Device Type"] == {"empty": 1, "dash": 0, "unknown_or_other": 0}
    assert result["missing"]["City"]["dash"] == 5
    assert result["exact_duplicate_rows"] == 1
    assert result["rows_sharing_user_and_timestamp"] == 3
    assert result["oddities"] == {"asn_500000_or_more": 1, "ip_in_10_0_0_0_8": 1,
                                  "empty_device_type": 1}


def test_logins_per_user(tmp_path):
    result = run(tmp_path, [
        login("2020-02-03 10:00:00", user=1),
        login("2020-02-03 11:00:00", user=1),
        login("2020-02-03 12:00:00", user=1, ok=False),
        login("2020-02-03 10:00:00", user=2),
        login("2020-02-03 10:00:00", user=3, ok=False),
    ])
    per_user = result["logins_per_user"]
    assert per_user["users_with_one_login"] == 2
    assert per_user["users_with_one_successful_login"] == 1
    assert per_user["users_with_no_successful_login"] == 1
    assert per_user["max"] == 3
    assert result["most_active_accounts"][0] == {"user_id": 1, "rows": 3, "successful": 2,
                                                 "share_of_rows": 0.6}


def test_takeover_history_needs_a_strictly_earlier_success(tmp_path):
    result = run(tmp_path, [
        login("2020-02-03 10:00:00", user=1),
        login("2020-03-03 10:00:00", user=1, ato=True),             # has history
        login("2020-02-03 10:00:00", user=2, ok=False),
        login("2020-03-03 10:00:00", user=2, ato=True),             # only a failure before
        login("2020-03-03 10:00:00", user=3),
        login("2020-03-03 10:00:00", user=3, ato=True),             # same timestamp
        login("2020-02-03 10:00:00", user=4),
        login("2020-04-03 10:00:00", user=4, ok=False, ato=True),   # failed takeover
    ])
    takeovers = result["takeovers"]
    assert takeovers["rows"] == 4
    assert takeovers["successful"] == 3
    assert takeovers["users"] == 4
    assert takeovers["with_earlier_success"] == 2
    assert takeovers["successful_with_earlier_success"] == 1
    assert takeovers["last"] == "2020-04-03 10:00:00.000"
    assert takeovers["by_month"] == [
        {"month": "2020-02", "logins": 3, "takeovers": 0, "successful": 0,
         "successful_with_earlier_success": 0},
        {"month": "2020-03", "logins": 4, "takeovers": 3, "successful": 3,
         "successful_with_earlier_success": 1},
        {"month": "2020-04", "logins": 1, "takeovers": 1, "successful": 0,
         "successful_with_earlier_success": 0},
    ]


def test_events_file_has_no_labels_or_banned_columns(tmp_path):
    out = make_raw(tmp_path, [login("2020-02-03 10:00:00")])
    with audit.connect(tmp_path / "spill") as con:
        columns = [c[0] for c in con.execute(f"from '{(out / 'events.parquet').as_posix()}'").description]
    assert columns == ["row_id", "user_id", "ts", "success", "ip", "country", "asn", "device",
                       "os", "browser"]


def test_bad_value_stops_the_conversion(tmp_path):
    with pytest.raises(Exception, match="(?i)convert|cast"):
        make_raw(tmp_path, [login("2020-02-03 10:00:00", asn="not a number")])
    assert not (tmp_path / "out" / "raw.parquet").exists()


def test_wrong_md5_stops(tmp_path):
    fake = tmp_path / "fake.zip"
    fake.write_bytes(b"not the dataset")
    with pytest.raises(SystemExit, match="MD5"):
        audit.check_md5(fake)


def test_events_file_stops_before_the_unlabelled_months(tmp_path):
    out = make_raw(tmp_path, [login("2020-11-30 23:59:59.999"), login("2020-12-01 00:00:00")])
    with audit.connect(tmp_path / "spill") as con:
        kept = con.execute(f"SELECT row_id FROM '{(out / 'events.parquet').as_posix()}'").fetchall()
    assert kept == [(0,)]
