import dataclasses
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import ABROAD, Browser, FakeLookup
from fastapi.testclient import TestClient
from test_login import attempts

from knownlogin_api import demo, main

EXPECTED = {   # score, reasons, decision
    "usual": (0, [], "allow"),
    "new_country_known_device": (65, ["NEW_COUNTRY", "NEW_NETWORK", "NEW_IP"], "challenge"),
    "new_device_at_home": (35, ["NEW_DEVICE_TYPE", "NEW_SOFTWARE"], "allow"),
    "copied_device": (25, ["NEW_NETWORK", "NEW_IP"], "allow"),
    "password_guessing_then_copied_device": (50, ["FAILED_BURST", "NEW_NETWORK", "NEW_IP"], "challenge"),
}


@pytest.fixture
def demo_app(settings):
    # No IP files and no accounts anywhere: demo mode must work without them.
    app = main.create_app(dataclasses.replace(settings, demo_mode=True))
    with TestClient(app):
        yield app


class Visitor(Browser):
    def __init__(self, app, **more):
        super().__init__(app, **more)
        self.me = self.post("/demo/visitor").json()

    def run(self, scenario, name=None, **more):
        return self.login(name or self.me["user"], self.me["password"], scenario=scenario, **more)

    def code(self, name=None):
        [found] = [c for c in self.get("/demo/codes").json()["codes"] if c["name"] == (name or self.me["user"])]
        return found["code"]

    def finish(self, scenario, db):
        """Run a scenario to the end and return what was saved."""
        reply = self.run(scenario).json()
        if reply["status"] == "code_needed":
            # As if 30 seconds had passed since the last code.
            db.execute("UPDATE users SET totp_last_step = 0 WHERE name = %s", [self.me["user"]])
            reply = self.post("/auth/mfa", json={"challenge_id": reply["challenge_id"],
                                                 "code": self.code()}).json()
        assert reply["status"] == "signed_in"
        return db.execute("""SELECT score, reasons, decision FROM login_attempts JOIN users ON users.id = user_id
                             WHERE name = %s ORDER BY login_attempts.id DESC LIMIT 1""", [self.me["user"]]).fetchone()


# --- the scenarios ---

@pytest.mark.parametrize("scenario", EXPECTED)
def test_each_scenario_gives_the_expected_decision(demo_app, db, scenario):
    assert Visitor(demo_app).finish(scenario, db) == EXPECTED[scenario]


def test_there_are_exactly_these_five_scenarios(demo_app):
    listed = Browser(demo_app).get("/demo/scenarios").json()
    assert [s["name"] for s in listed] == list(EXPECTED) and all(s["description"] for s in listed)


def test_every_scenario_twice_gives_the_same_result(demo_app, db, store):
    visitor = Visitor(demo_app)
    for scenario in [*EXPECTED, *reversed(EXPECTED)]:
        store.delete(*store.keys("limit:*"))
        assert visitor.finish(scenario, db) == EXPECTED[scenario], scenario


def test_two_visitors_at_once_do_not_disturb_each_other(demo_app, db, store):
    one, two = Visitor(demo_app), Visitor(demo_app)
    orders = [(one, list(EXPECTED)), (two, list(reversed(EXPECTED)))]
    for _ in range(2):
        with ThreadPoolExecutor(2) as pool:
            for step in range(5):
                store.delete(*store.keys("limit:*"))
                results = pool.map(lambda pair: (pair[1][step], pair[0].finish(pair[1][step], db)), orders)
                assert all(got == EXPECTED[scenario] for scenario, got in results)


def test_wrong_passwords_of_the_visitor_do_not_leak_into_the_next_scenario(demo_app, db):
    visitor = Visitor(demo_app)
    for _ in range(3):
        assert visitor.login(visitor.me["user"], "wrong", scenario="usual").status_code == 401
    assert visitor.finish("usual", db) == EXPECTED["usual"]


def test_a_reset_keeps_old_attempts_for_the_analyst(demo_app, db):
    visitor = Visitor(demo_app)
    visitor.finish("usual", db)
    before = len(attempts(db))
    visitor.finish("copied_device", db)
    assert len(attempts(db)) == before + 1


def test_the_history_covers_every_part_of_the_day(demo_app, db):
    """So "unusual hour" never fires, whatever time the demo is run."""
    Visitor(demo_app)
    blocks = db.execute("""SELECT extract(hour FROM trusted_at AT TIME ZONE 'UTC')::int / 6, count(*)
                           FROM login_attempts GROUP BY 1 ORDER BY 1""").fetchall()
    assert blocks == [(0, 10), (1, 10), (2, 10), (3, 10)]


# --- the client sends only a scenario name ---

@pytest.mark.parametrize("more", [{"ip": "1.1.1.1"}, {"country": "NO"}, {"device": "mobile"}, {"score": 0}])
def test_extra_fields_are_refused(demo_app, more):
    assert Visitor(demo_app).run("usual", **more).status_code == 422


def test_an_unknown_or_missing_scenario_is_refused(demo_app):
    visitor = Visitor(demo_app)
    assert visitor.run("something").status_code == 422
    assert visitor.login(visitor.me["user"], visitor.me["password"]).status_code == 422


def test_the_connection_and_headers_do_not_change_a_scenario(demo_app, db):
    visitor = Visitor(demo_app, ip=ABROAD, agent="curl/8.0")
    visitor.headers["X-Forwarded-For"] = "1.1.1.1"
    assert visitor.finish("usual", db) == EXPECTED["usual"]


# --- temporary users ---

def test_a_visitor_is_gone_after_one_hour(demo_app, db):
    old, new = Visitor(demo_app), Visitor(demo_app)
    old.finish("usual", db)
    seconds = db.execute("SELECT DISTINCT extract(epoch FROM expires_at - created_at) FROM users").fetchall()
    assert all(3590 < s <= 3600 for (s,) in seconds)

    db.execute("UPDATE users SET expires_at = now() WHERE name LIKE %s", [old.me["user"] + "%"])
    assert old.get("/auth/me").status_code == 401
    assert old.run("usual").status_code == 401
    assert old.get("/demo/codes").status_code == 401
    db.execute("""INSERT INTO users (name, password_hash, totp_secret) VALUES ('real', 'x', 'x')""")
    demo.delete_expired(demo_app.state.context.pool)
    names = {name for (name,) in db.execute("SELECT name FROM users").fetchall()}
    assert names == {new.me["user"], new.me["analyst"], "real"}
    # 40 of the new visitor, and the late try of the old one, which belongs to nobody.
    assert db.execute("SELECT count(user_id), count(*) FROM login_attempts").fetchone() == (40, 41)
    db.execute("UPDATE login_attempts SET at = at - interval '1 hour' WHERE user_id IS NULL")
    demo.delete_expired(demo_app.state.context.pool)
    assert db.execute("SELECT count(*) FROM login_attempts").fetchone() == (40,)


def test_expired_visitors_are_deleted_when_the_api_runs(settings, db):
    db.execute("""INSERT INTO users (name, password_hash, totp_secret, demo, expires_at)
                  VALUES ('old', 'x', 'x', true, now()), ('real', 'x', 'x', false, NULL)""")
    app = main.create_app(dataclasses.replace(settings, demo_mode=True))
    with TestClient(app):
        for _ in range(200):
            left = db.execute("SELECT name FROM users").fetchall()
            if left == [("real",)]:
                break
            time.sleep(0.01)
    assert left == [("real",)]


def test_visitors_are_limited(demo_app, store, monkeypatch):
    replies = [Browser(demo_app).post("/demo/visitor").status_code for _ in range(11)]
    assert replies == [200] * 10 + [429]
    store.flushdb()
    monkeypatch.setattr(demo, "MAX_VISITORS", 10)
    assert Browser(demo_app).post("/demo/visitor").status_code == 503


# --- codes ---

def test_a_visitor_sees_only_their_own_codes(demo_app):
    one, two = Visitor(demo_app), Visitor(demo_app)
    seen = {c["name"] for c in one.get("/demo/codes").json()["codes"]}
    assert seen == {one.me["user"], one.me["analyst"]} and not seen & {two.me["user"], two.me["analyst"]}
    assert Browser(demo_app).get("/demo/codes").status_code == 401
    guess = Browser(demo_app)
    guess.cookies.set("__Host-visitor", one.me["user"])
    assert guess.get("/demo/codes").status_code == 401


def test_the_codes_never_show_a_normal_user(demo_app, db, store):
    """Not even if the visitor's own record named one."""
    visitor = Visitor(demo_app)
    db.execute("INSERT INTO users (name, password_hash, totp_secret) VALUES ('real', 'x', 'x')")
    [key] = store.keys("visitor:*")
    store.set(key, '{"names": ["real"]}')
    reply = visitor.get("/demo/codes")
    assert reply.status_code == 401 and "real" not in reply.text


def test_a_used_code_is_not_shown_again(demo_app):
    visitor = Visitor(demo_app)
    challenge = visitor.run("new_country_known_device").json()["challenge_id"]
    assert visitor.post("/auth/mfa", json={"challenge_id": challenge, "code": visitor.code()}).status_code == 200
    assert visitor.code() is None
    assert 0 < visitor.get("/demo/codes").json()["next_code_in"] <= 30


# --- the two modes stay apart ---

@pytest.mark.parametrize("demo_mode", [True, False])
def test_there_is_no_docs_page_in_either_mode(settings, demo_mode):
    app = main.create_app(dataclasses.replace(settings, demo_mode=demo_mode), FakeLookup())
    with TestClient(app) as one:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert one.get(path).status_code == 404


def test_no_demo_route_exists_in_normal_mode(app, ann):
    one = Browser(app)
    one.login()
    for path in ("/demo/codes", "/demo/scenarios"):
        assert one.get(path).status_code == 404
    assert one.post("/demo/visitor").status_code == 404


def test_a_normal_user_cannot_use_demo_mode_and_the_other_way_round(app, ann, demo_app):
    inside = Browser(app)
    inside.login()
    assert Browser(demo_app).login(scenario="usual").status_code == 401
    carried = Browser(demo_app)
    carried.cookies.update(inside.cookies)
    assert carried.get("/auth/me").status_code == 401

    visitor = Visitor(demo_app)
    visitor.run("usual")
    assert Browser(app).login(visitor.me["user"], visitor.me["password"]).status_code == 401
    carried = Browser(app)
    carried.cookies.update(visitor.cookies)
    assert carried.get("/auth/me").status_code == 401
