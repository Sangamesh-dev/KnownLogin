"""How long do scoring and a whole login take? Uses the empty test database, about a minute.

    docker compose --profile test run --rm --build tests python scripts/measure_speed.py

A whole login includes the Argon2 password check, which is slow on purpose. It runs inside one
process, so it includes no network time. Each timed login adds one login to the history.
"""

import os
import statistics
import sys
import time
import warnings

import psycopg
import redis

warnings.filterwarnings("ignore")
sys.path.append("tests_api")
from conftest import HOME, PASSWORD, Browser, FakeLookup, TestClient  # noqa: E402
from owner import OWNER, alembic  # noqa: E402

from knownlogin_api import rules, users  # noqa: E402
from knownlogin_api.main import create_app  # noqa: E402
from knownlogin_api.scoring import Login, score  # noqa: E402
from knownlogin_api.settings import Settings  # noqa: E402

SCORES, LOGINS, OTHER_USERS = 1000, 200, 300
SEEN = Login(HOME, "NO", 100, "desktop", "Windows", "Chrome")
HISTORY = """INSERT INTO login_attempts (user_id, demo, at, ip, country, asn, device, os, browser,
                 decision, outcome, completed_at, trusted_at)
             SELECT id, false, t, '192.0.2.' || n %% 5, 'NO', 100, 'desktop', 'Windows', 'Chrome',
                 'allow', 'succeeded', t, t
             FROM users, generate_series(1, %s) n, LATERAL (SELECT now() - n * interval '7 hours' AS t) times
             WHERE name LIKE %s"""


def show(what: str, seconds: list[float]) -> None:
    ms = sorted(1000 * s for s in seconds)
    print(f"  {what}: median {statistics.median(ms):.1f} ms, "
          f"95th percentile {ms[int(len(ms) * 0.95)]:.1f} ms ({len(ms)} runs)")


def timed(action) -> float:
    start = time.perf_counter()
    action()
    return time.perf_counter() - start


if not os.environ["PGDATABASE"].endswith("_test"):
    raise SystemExit("This empties the database, so it only runs on the test database.")
alembic("upgrade", "head")
settings, live = Settings.from_env(), rules.load()
store = redis.Redis.from_url(settings.redis_url)
app = create_app(settings, FakeLookup())
with TestClient(app), psycopg.connect(**OWNER, autocommit=True) as con:
    con.execute("SET session_replication_role = replica")   # the analyst log refuses this otherwise
    con.execute("TRUNCATE users, login_attempts, analyst_log")
    con.execute("RESET session_replication_role")
    password_hash = users.HASHER.hash(PASSWORD)
    ids = {n: users.add(con, app.state.context.fernet, f"user{n}", password_hash)[0] for n in (10, 100, 1000)}
    for n in range(OTHER_USERS):
        users.add(con, app.state.context.fernet, f"other{n}", password_hash)
    con.execute(HISTORY, [1000, "other%"])
    for n in ids:
        con.execute(HISTORY, [n, f"user{n}"])
    con.execute("VACUUM ANALYZE login_attempts")
    print(f"{con.execute('SELECT count(*) FROM login_attempts').fetchone()[0]} saved logins in total")
    browser = Browser(app)
    for n, user_id in ids.items():
        now = con.execute("SELECT now()").fetchone()[0]
        print(f"User with {n} earlier logins")
        show("scoring", [timed(lambda: score(con, live, user_id, SEEN, now)) for _ in range(SCORES)])
        times = []
        for _ in range(LOGINS):
            store.flushdb()   # or the rate limits would stop this
            times.append(timed(lambda: browser.login(f"user{n}").raise_for_status()))
        show("whole login", times)
    password = [timed(lambda: users.HASHER.verify(password_hash, PASSWORD)) for _ in range(100)]
    show("of which the password check", password)
