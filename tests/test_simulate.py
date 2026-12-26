"""Simulator tests on an invented crowd. Expected values are worked out in plain Python."""

import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from knownlogin import audit, features, simulate, split
from test_features import CUTOFFS, TEST_START, clean, event, write_events

VALIDATION_START = datetime.fromisoformat(CUTOFFS["validation_start"])
SIZES = {"train": 60, "validation": 40}
FIELDS = ["ip", "country", "asn", "device", "os", "browser"]
DEVICES = [("mobile", "iOS 13.4", "Safari 13.0"), ("mobile", "Android 10", "Chrome Mobile 80.0"),
           ("desktop", "Windows 10", "Chrome 80.0"), ("desktop", "Mac OS X 10.15", "Firefox 72.0"),
           ("tablet", "iOS 13.4", "Safari 13.0"), ("desktop", "Ubuntu 18", "Firefox 72.0")]


def crowd(seed=3, users=400, logins=12, shared_ips=False):
    """Users with a home country, two IPs and one or two devices, around the train cutoff."""
    rng = random.Random(seed)
    rows = []
    for user in range(users):
        home = rng.choice(["NO", "NO", "NO", "SE", "US"])
        ips = [(f"{user}.0.0.{i}", home, rng.choice([100, 200, 300])) for i in range(2)]
        if shared_ips:
            ips = [(f"{home}.{i}", home, 100) for i in rng.sample(range(6), 2)]
        devices = rng.sample(DEVICES, rng.choice([1, 2]))
        for _ in range(logins):
            ip, country, asn = rng.choice(ips)
            device, os, browser = rng.choice(devices)
            ts = VALIDATION_START - timedelta(days=30) + timedelta(
                milliseconds=rng.randrange(80 * 86_400_000))
            rows.append(event(len(rows), user=user, ts=ts, ok=rng.random() < 0.8, ip=ip,
                              country=country, asn=asn, device=device, os=os, browser=browser))
    return rows


def lonely_users():
    """Ten users, each alone in a country, so types B and C cannot be built for them."""
    return [event(200_000 + 10 * user + i, user=user, country=f"X{user}", ip=f"8.8.{user}.8",
                  ts=VALIDATION_START + timedelta(days=i)) for user in range(9_100, 9_110)
            for i in range(6)]


class World:
    """The simulator's output next to the real logins it came from."""

    def __init__(self, folder, rows, sizes=SIZES):
        folder.mkdir()
        self.rows = {r["row_id"]: r for r in rows}
        with audit.connect(folder / "spill") as con:
            write_events(con, rows, folder / "events.parquet")
            features.build(con, folder / "events.parquet", folder / "features", CUTOFFS)
            before = {p.name: p.read_bytes() for p in (folder / "features").iterdir()}
            self.summary = simulate.build(con, folder, CUTOFFS, sizes)
            self.checks = simulate.check(con, folder, CUTOFFS, sizes)
            self.real_features_unchanged = before == {
                p.name: p.read_bytes() for p in (folder / "features").iterdir()}
            sim = (folder / "sim").as_posix()
            self.attacks = audit.fetch_dicts(con, f"FROM '{sim}/attacks.parquet' ORDER BY attack_id")
            self.worlds = defaultdict(list)
            for row in audit.fetch_dicts(con, f"FROM '{sim}/events.parquet'"):
                self.worlds[row["user_id"]].append(row)

    def of(self, *kinds):
        found = [a for a in self.attacks if a["kind"] in kinds]
        assert found
        return found

    def victim(self, attack):
        return self.rows[attack["victim_row_id"]]

    def earlier(self, attack):
        """The victim's earlier successful logins, cleaned, oldest first."""
        me = self.victim(attack)
        past = [r for r in self.rows.values()
                if r["user_id"] == me["user_id"] and r["success"] and r["ts"] < me["ts"]]
        return [clean(r) for r in sorted(past, key=lambda r: r["ts"])]


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return World(tmp_path_factory.mktemp("sim") / "w", crowd())


def pick(row, columns=FIELDS):
    return [row[c] for c in columns]


def device_of(cleaned):
    return cleaned["device"], cleaned["os"], cleaned["browser"]


def usual(values):
    """Most common value; the most recent one wins a tie."""
    counts = Counter(values)
    best = max(counts.values())
    return next(v for v in reversed(values) if counts[v] == best)


# --- each type changes only what it should ---

def test_user_and_time_are_always_the_victims(world):
    for attack in world.attacks:
        assert attack["ts"] == world.victim(attack)["ts"]
        assert attack["user_id"] == world.victim(attack)["user_id"]


def test_originals_keep_every_field(world):
    for attack in world.of("original"):
        assert pick(attack) == pick(world.victim(attack))


def test_a_and_b_copy_one_whole_login_of_another_user_in_the_same_period(world):
    for attack in world.of("A", "B"):
        donor = world.rows[attack["donor_row_id"]]
        assert pick(attack) == pick(donor)
        assert donor["success"] and donor["user_id"] != attack["user_id"]
        assert (donor["ts"] < VALIDATION_START) == (attack["period"] == "train")
        assert donor["ts"] < TEST_START


def test_a_and_b_have_a_new_ip_and_a_new_device(world):
    for attack in world.of("A", "B"):
        seen = world.earlier(attack) + [clean(world.victim(attack))]
        fake = clean(attack | {"row_id": 0, "success": True})
        assert fake["ip"] not in {s["ip"] for s in seen}
        assert device_of(fake) not in {device_of(s) for s in seen}


SIM = Path("data/processed/full/sim")


@pytest.mark.skipif(not SIM.exists(), reason="needs the week 2 run")
@pytest.mark.parametrize("period, familiar, total", [("train", 477, 39_995), ("validation", 536, 19_998)])
def test_how_many_a_and_b_attacks_use_only_familiar_values(period, familiar, total):
    """The 1.2% and 2.7% in reports/week2.md."""
    assert duckdb.sql(f"""
        SELECT count(*) FILTER (new_device_type = 0 AND new_os = 0 AND browser_share > 0),
               count(*) FILTER (new_ip = 1), count(*)
        FROM '{SIM.as_posix()}/attacks.parquet' a JOIN '{SIM.as_posix()}/features/*.parquet' f
             ON f.row_id = a.attack_id
        WHERE a.kind IN ('A', 'B') AND a.period = '{period}'""").fetchall() == [(familiar, total, total)]


def test_b_and_c_come_from_the_victims_usual_country(world):
    for attack in world.of("B", "C"):
        assert attack["country"] == usual([e["country"] for e in world.earlier(attack)])
    abroad = [a["abroad"] for a in world.of("A")]
    assert any(abroad) and not all(abroad)
    assert not any(a["abroad"] for a in world.of("B", "C"))


def test_c_has_a_new_ip_but_the_victims_usual_device(world):
    network = ["ip", "country", "asn"]
    for attack in world.of("C"):
        past = world.earlier(attack)
        donor = world.rows[attack["donor_row_id"]]
        assert pick(attack, network) == pick(donor, network)
        assert donor["user_id"] != attack["user_id"]
        fake = clean(attack | {"row_id": 0, "success": True})
        assert fake["ip"] not in {e["ip"] for e in past}
        assert device_of(fake) == usual([device_of(e) for e in past])


def test_d_copies_one_earlier_login_of_the_same_user(world):
    for attack in world.of("D"):
        source = world.rows[attack["donor_row_id"]]
        assert pick(attack) == pick(source)
        assert source["user_id"] == attack["user_id"]
        assert source["success"] and source["ts"] < attack["ts"]


@pytest.mark.parametrize("rows", [
    # 40 users on 18 IPs: most random donors have an IP the victim already used.
    crowd(users=40, shared_ips=True),
    # Two users per country and a new IP on every login: half of the possible donor logins are
    # the victim's own, and the later ones look just like a stranger's.
    [r | {"ip": f"1.1.1.{r['row_id']}", "country": f"C{r['user_id'] // 2}"}
     for r in crowd(users=60)],
], ids=["shared-ips", "always-new-ips"])
def test_attackers_are_new_and_never_the_victim(tmp_path, rows):
    result = World(tmp_path / "w", rows, {"train": 40, "validation": 40})
    for attack in result.of("A", "B", "C"):
        assert result.rows[attack["donor_row_id"]]["user_id"] != attack["user_id"]
        assert attack["ip"] not in {e["ip"] for e in result.earlier(attack)}
        assert attack["ip"] != result.victim(attack)["ip"]


# --- victims ---

def test_victims_do_not_overlap_and_appear_once(world):
    by_period = defaultdict(list)
    for attack in world.of("original"):
        by_period[attack["period"]].append(attack["user_id"])
    train, validation = by_period["train"], by_period["validation"]
    assert len(train) == SIZES["train"] and len(validation) == SIZES["validation"]
    assert len(set(train)) == len(train) and len(set(validation)) == len(validation)
    assert not set(train) & set(validation)
    assert {a["kind"] for a in world.attacks if a["period"] == "train"} == {"original", "A", "B"}
    assert all(world.earlier(a) for a in world.of("original"))


def test_a_victim_no_attack_fits_is_skipped_and_counted(tmp_path):
    # Everyone becomes a victim, so the lonely users in the validation pool are included.
    result = World(tmp_path / "w", crowd(users=60) + lonely_users(),
                   {"train": 1000, "validation": 1000})
    alone = [a for a in result.attacks if a["user_id"] >= 9_000 and a["period"] == "validation"]
    assert alone and {a["kind"] for a in alone} == {"original", "A", "D"}
    assert not any(a["complete"] for a in alone)
    counts = result.summary["validation"]
    victims = {a["user_id"] for a in alone}
    assert counts["skipped"]["B"] >= len(victims) and counts["skipped"]["C"] >= len(victims)
    assert counts["dropped_victims"] == counts["victims"] - counts["complete_victims"] > 0


# --- isolation and fingerprints ---

def test_each_attack_sits_alone_at_the_end_of_a_copy_of_the_victims_history(world):
    for attack in world.attacks:
        *_, last = history = sorted(world.worlds[attack["attack_id"]], key=lambda r: r["ts"])
        assert last["row_id"] == attack["attack_id"] and pick(last) == pick(attack)
        copies = [(r["ts"], r["success"], *pick(r)) for r in history[:-1]]
        me = world.victim(attack)
        real = [(r["ts"], r["success"], *pick(r)) for r in world.rows.values()
                if r["user_id"] == me["user_id"] and r["ts"] < me["ts"]
                and (r["success"] or r["ts"] >= me["ts"] - timedelta(hours=24))]
        assert sorted(copies) == sorted(real)


def test_simulated_logins_never_change_real_features(world):
    assert world.real_features_unchanged


def test_unchanged_victims_get_exactly_their_week_1_features(world):
    for period in ("train", "validation"):
        assert world.checks[period]["feature_mismatches"] == 0
        assert world.checks[period]["originals"] == SIZES[period]


def test_the_exact_check_notices_a_difference(tmp_path):
    rows = crowd(users=60)
    result = World(tmp_path / "w", rows, {"train": 20, "validation": 10})
    folder = tmp_path / "w"
    with audit.connect(folder / "spill") as con:
        victim = next(r for r in result.attacks if r["kind"] == "original")["victim_row_id"]
        for path in (folder / "features").iterdir():
            con.execute(f"CREATE OR REPLACE TABLE t AS FROM '{path.as_posix()}'")
            con.execute(f"UPDATE t SET fails_24h = fails_24h + 1 WHERE row_id = {victim}")
            con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT parquet)")
        checks = simulate.check(con, folder, CUTOFFS, {"train": 20, "validation": 10})
    assert sum(c["feature_mismatches"] for c in checks.values()) == 1


def test_same_seed_gives_the_same_attacks(tmp_path):
    rows = crowd(users=60)
    first, second = (World(tmp_path / name, rows, {"train": 20, "validation": 10}).attacks
                     for name in ("one", "two"))
    assert first == second


def test_week_1_split_is_still_frozen():
    assert split.load_split() == CUTOFFS
