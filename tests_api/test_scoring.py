"""The live scoring must give exactly what the offline code of week 1 gives."""

from datetime import UTC, datetime, timedelta

import duckdb
import pytest
import test_features as offline

from knownlogin import features, rules
from knownlogin_api import client, scoring
from knownlogin_api import rules as live_rules

NOW = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
LIVE = live_rules.load()
USUAL = scoring.Login("192.0.2.1", "NO", 100, "desktop", "Windows", "Chrome")


def offline_results(tmp_path, events):
    con = duckdb.connect()
    source, folder = tmp_path / "events.parquet", tmp_path / "features"
    offline.write_events(con, events, source)
    expected = offline.fast_features(con, source, folder)
    rules.score(con, folder, source)
    scored = con.execute("SELECT row_id, score, reasons FROM scored").fetchall()
    assert len(scored) == len(expected)
    return {row: (expected[row], score, reasons) for row, score, reasons in scored}


def as_login(e):
    """What the live API would save for this row of the dataset."""
    parsed = bool((e["device"] or "").strip(client.SPACES))
    return scoring.Login(client.known(e["ip"]), client.known(e["country"]), e["asn"],
                         client.known(e["device"]), client.family(e["os"]) if parsed else None,
                         client.family(e["browser"]) if parsed else None)


def add_users(db, count):
    return [i for (i,) in db.execute(
        """INSERT INTO users (name, password_hash, totp_secret)
           SELECT 'user' || n, 'x', 'x' FROM generate_series(1, %s) n RETURNING id""", [count])]


def add_trusted(db, user, at, login):
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, ip, country, asn, device, os, browser,
                      decision, outcome, completed_at, trusted_at)
                  VALUES (%s, false, %s, %s, %s, %s, %s, %s, %s, 'allow', 'succeeded', %s, %s)""",
               [user, at, login.ip, login.country, login.asn, login.device, login.os,
                login.browser, at, at])


def add_failure(db, user, at):
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, failed_at)
                  VALUES (%s, false, %s, 'reject', 'wrong_password', %s)""", [user, at, at])


@pytest.mark.parametrize("seed", range(6))
def test_live_scoring_equals_the_offline_code(db, tmp_path, seed):
    events = offline.random_events(seed)
    for e in [e for e in events if e["success"]][::20]:   # some logins right after a burst
        events += [offline.event(len(events) + n, user=e["user_id"], ok=False,
                                 ts=e["ts"] - timedelta(minutes=n)) for n in range(4)]
    expected = offline_results(tmp_path, events)
    ids = dict(enumerate(add_users(db, 25)))
    for e in events:
        user, at = ids[e["user_id"]], e["ts"].replace(tzinfo=UTC)
        add_trusted(db, user, at, as_login(e)) if e["success"] else add_failure(db, user, at)

    # A server or session that is not in UTC must not move the 6-hour blocks.
    db.execute("SET TIME ZONE 'Asia/Kolkata'")
    fired = set()
    for e in events:
        if e["row_id"] in expected:
            got = scoring.score(db, LIVE, ids[e["user_id"]], as_login(e), e["ts"].replace(tzinfo=UTC))
            assert (got.features, got.score, got.reasons) == expected[e["row_id"]], e
            fired.update(got.reasons)
    assert len(expected) > 700 and fired >= {rule.code for rule in LIVE.rules} - {"UNUSUAL_HOUR"}


def test_the_edges_match_too(db, tmp_path):
    """The limits of each rule: 1 hour, 24 hours, 3 and 10 failures, and a share of 5%."""
    day, hour, tiny = timedelta(days=1), timedelta(hours=1), timedelta(microseconds=1)
    base, events = offline.BASE, []

    def add(user, ts, **more):
        events.append(offline.event(len(events), user=user, ts=ts, **more))

    # A night login after 1 in 20, 1 in 21, 0 in 10 and 0 in 9 earlier night logins.
    for user, mornings, nights in ((0, 19, 1), (1, 20, 1), (2, 10, 0), (3, 9, 0)):
        for n in range(mornings):
            add(user, base - (n + 2) * day)
        if nights:
            add(user, base - 30 * day - 8 * hour)
        add(user, base - 8 * hour)
    for user, gap, count in ((4, hour, 3), (5, hour + tiny, 3), (6, 24 * hour, 10),
                             (7, 24 * hour + tiny, 10), (8, hour, 2), (9, 24 * hour, 9)):
        add(user, base - 9 * day)
        for _ in range(count):
            add(user, base - gap, ok=False)
        add(user, base)
        add(user, base, ok=False)   # the same moment is not earlier
    expected = offline_results(tmp_path, events)

    ids = dict(enumerate(add_users(db, 10)))
    for e in events:
        user, at = ids[e["user_id"]], e["ts"].replace(tzinfo=UTC)
        add_trusted(db, user, at, as_login(e)) if e["success"] else add_failure(db, user, at)
    reasons = {}
    for e in events:
        if e["row_id"] in expected:
            got = scoring.score(db, LIVE, ids[e["user_id"]], as_login(e), e["ts"].replace(tzinfo=UTC))
            assert (got.features, got.score, got.reasons) == expected[e["row_id"]], e
            if e["ts"] >= base - 8 * hour:
                reasons[e["user_id"]] = got.reasons
    assert reasons == {0: [], 1: ["UNUSUAL_HOUR"], 2: ["UNUSUAL_HOUR"], 3: [], 4: ["FAILED_BURST"], 5: [],
                       6: ["FAILED_BURST"], 7: [], 8: [], 9: []}


def test_the_first_login_is_marked_and_scores_nothing(db):
    [user] = add_users(db, 1)
    got = scoring.score(db, LIVE, user, USUAL, NOW)
    assert (got.score, got.reasons, got.features["no_history"]) == (0, [], 1)


# --- an ordinary update of the same browser or system is not new ---

WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
KIT = "AppleWebKit/537.36 (KHTML, like Gecko)"
APPLE = "AppleWebKit/605.1.15 (KHTML, like Gecko)"


def iphone(system):
    return f"Mozilla/5.0 (iPhone; CPU iPhone OS {system} like Mac OS X)"


# Safari does not exist on Windows or Android. Each pair is before and after an update.
UPDATES = {
    "Chrome, Windows": (f"{WINDOWS} {KIT} Chrome/125.0.0.0 Safari/537.36",
                        f"{WINDOWS} {KIT} Chrome/143.0.0.0 Safari/537.36"),
    "Chrome, Windows 7 to 10": (
        f"Mozilla/5.0 (Windows NT 6.1; Win64; x64) {KIT} Chrome/109.0.0.0 Safari/537.36",
        f"{WINDOWS} {KIT} Chrome/143.0.0.0 Safari/537.36"),
    "Chrome, macOS": (
        f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_14_6) {KIT} Chrome/88.0.4324.150 Safari/537.36",
        f"{MAC} {KIT} Chrome/143.0.0.0 Safari/537.36"),
    "Chrome, Android": (
        f"Mozilla/5.0 (Linux; Android 13; Pixel 7) {KIT} Chrome/109.0.5414.86 Mobile Safari/537.36",
        # Newer versions always claim to be an "Android 10; K".
        f"Mozilla/5.0 (Linux; Android 10; K) {KIT} Chrome/143.0.0.0 Mobile Safari/537.36"),
    "Chrome, iPhone": (
        f"{iphone('17_5')} {APPLE} CriOS/125.0.6422.80 Mobile/15E148 Safari/604.1",
        f"{iphone('26_1')} {APPLE} CriOS/143.0.7499.92 Mobile/15E148 Safari/604.1"),
    "Edge, Windows": (f"{WINDOWS} {KIT} Chrome/125.0.0.0 Safari/537.36 Edg/125.0.2535.51",
                      f"{WINDOWS} {KIT} Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0"),
    "Edge, macOS": (f"{MAC} {KIT} Chrome/125.0.0.0 Safari/537.36 Edg/125.0.2535.51",
                    f"{MAC} {KIT} Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0"),
    "Edge, Android": (
        f"Mozilla/5.0 (Linux; Android 10; K) {KIT} Chrome/125.0.0.0 Mobile Safari/537.36 EdgA/125.0.2535.51",
        f"Mozilla/5.0 (Linux; Android 10; K) {KIT} Chrome/143.0.0.0 Mobile Safari/537.36 EdgA/143.0.0.0"),
    "Edge, iPhone": (
        f"{iphone('17_5_1')} {APPLE} Version/17.0 EdgiOS/125.0.2535.60 Mobile/15E148 Safari/604.1",
        f"{iphone('18_6')} {APPLE} Version/18.0 EdgiOS/143.0.3650.75 Mobile/15E148 Safari/604.1"),
    "Firefox, Windows": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0"),
    "Firefox, macOS": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.14; rv:115.0) Gecko/20100101 Firefox/115.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:145.0) Gecko/20100101 Firefox/145.0"),
    "Firefox, Android": (
        "Mozilla/5.0 (Android 13; Mobile; rv:126.0) Gecko/126.0 Firefox/126.0",
        "Mozilla/5.0 (Android 16; Mobile; rv:145.0) Gecko/145.0 Firefox/145.0"),
    "Firefox, iPhone": (
        f"{iphone('17_5')} {APPLE} FxiOS/126.0 Mobile/15E148 Safari/605.1.15",
        f"{iphone('18_7')} {APPLE} FxiOS/145.0 Mobile/15E148 Safari/605.1.15"),
    "Safari, macOS": (
        f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_14_6) {APPLE} Version/14.1.2 Safari/605.1.15",
        f"{MAC} {APPLE} Version/26.1 Safari/605.1.15"),
    "Safari, iPhone": (
        f"{iphone('17_5_1')} {APPLE} Version/17.5 Mobile/15E148 Safari/604.1",
        # From iOS 26 on, Safari keeps claiming iOS 18.
        f"{iphone('18_7')} {APPLE} Version/26.1 Mobile/15E148 Safari/604.1"),
}


@pytest.mark.parametrize("before, after", UPDATES.values(), ids=UPDATES)
def test_an_update_on_the_same_device_is_not_new(db, before, after):
    [user] = add_users(db, 1)
    old, new = client.device(before), client.device(after)
    # If the parser knew nothing, "not new" would prove nothing.
    assert None not in old
    add_trusted(db, user, NOW - timedelta(days=1), scoring.Login("192.0.2.1", "NO", 100, *old))
    got = scoring.score(db, LIVE, user, scoring.Login("192.0.2.1", "NO", 100, *new), NOW)
    assert (got.score, got.reasons) == (0, [])


def test_but_another_browser_or_device_is_new(db):
    [user] = add_users(db, 1)
    chrome, edge = client.device(UPDATES["Chrome, Windows"][0]), client.device(UPDATES["Edge, Windows"][0])
    phone = client.device(UPDATES["Safari, iPhone"][0])
    add_trusted(db, user, NOW - timedelta(days=1), scoring.Login("192.0.2.1", "NO", 100, *chrome))
    for other, reasons in ((edge, ["NEW_SOFTWARE"]), (phone, ["NEW_DEVICE_TYPE", "NEW_SOFTWARE"])):
        assert scoring.score(db, LIVE, user, scoring.Login("192.0.2.1", "NO", 100, *other),
                             NOW).reasons == reasons
