import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import ABROAD, CAFE, HOME, Browser
from test_demo import EXPECTED, Visitor, demo_app  # noqa: F401
from test_login import attempts
from test_mfa import enter, risky, wrong  # noqa: F401

from knownlogin_api import demo


@pytest.fixture
def eva(add_user, browser, ann):
    """A signed-in analyst. Ann already has one trusted login, with ID 1. Eva's own is ID 2."""
    codes = add_user("eva", "analyst")
    one = browser()
    one.challenge = one.login("eva").json()["challenge_id"]
    assert enter(one, codes.now()).status_code == 200
    return one


def judge(analyst, login_id, verdict, note="called the user"):
    return analyst.change(f"/analyst/logins/{login_id}/verdict", {"verdict": verdict, "note": note})


# --- who may do this ---

def every_analyst_route(app):
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/analyst"):
            for method in methods:
                yield method.upper(), path.replace("{login_id}", "1").replace("{user_id}", "1").replace("{name}", "cutoffs")


def test_only_analysts_reach_analyst_routes(app, ann, browser):
    routes = list(every_analyst_route(app))
    assert len(routes) == 5
    user = browser()
    csrf = user.login().json()["csrf_token"]
    for method, path in routes:
        body = {"verdict": "real_user", "note": "x"} if path.endswith("verdict") else {"note": "x"}
        more = {"json": body, "headers": {"X-CSRF-Token": csrf}} if method == "POST" else {}
        assert browser().request(method, path, **more).status_code == 401, path
        assert user.request(method, path, **more).status_code == 403, path


def test_losing_the_role_works_at_once(eva, db):
    assert eva.get("/analyst/logins").status_code == 200
    db.execute("UPDATE users SET role = 'user' WHERE name = 'eva'")
    assert eva.get("/analyst/logins").status_code == 403


def test_changes_need_the_csrf_token(eva, db):
    body = {"verdict": "takeover", "note": "x"}
    assert eva.post("/analyst/logins/1/verdict", json=body).status_code == 403
    assert eva.post("/analyst/users/1/unlock", json={"note": "x"}).status_code == 403
    assert attempts(db)[0]["verdict"] is None


# --- the list ---

def ids(reply):
    assert reply.status_code == 200, reply.text
    return [row["id"] for row in reply.json()["logins"]]


def test_list_filters(eva, browser):
    browser(ABROAD).login()                 # 3: 65, waiting for a code
    browser().login(password="wrong")       # 4
    browser().login("nobody", "wrong")      # 5
    judge(eva, 3, "takeover")
    for query, expected in {
        "": [5, 4, 3, 2, 1], "user=ANN": [4, 3, 1], "user=nobody": [], "decision=challenge": [3, 2],
        "outcome=wrong_password": [5, 4], "reason=NEW_COUNTRY": [3], "min_score=45": [3],
        "no_history=true": [2, 1], "verdict=takeover": [3], "verdict=none": [5, 4, 2, 1],
        "user=ann&decision=allow": [1], "since=2999-01-01T00:00:00Z": [], "until=2999-01-01T00:00:00Z&min_score=1": [3],
    }.items():
        assert ids(eva.get(f"/analyst/logins?{query}")) == expected, query
    row = eva.get("/analyst/logins?min_score=45").json()["logins"][0]
    assert (row["user"], row["country"], row["ip"], row["score"]) == ("ann", "BR", ABROAD, 65)


def test_pages_have_no_gaps_or_repeats_while_logins_arrive(eva, browser, db):
    db.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, failed_at)
                  SELECT 1, false, '2026-01-01', 'reject', 'wrong_password', '2026-01-01'
                  FROM generate_series(1, 23)""")   # all at the same moment
    wanted, seen, before = ids(eva.get("/analyst/logins?limit=100")), [], ""
    while before is not None:
        reply = eva.get(f"/analyst/logins?limit=5{before and f'&before={before}'}")
        seen += ids(reply)
        before = reply.json()["next_before"]
        browser().login(password="wrong")
    assert seen == wanted and len(seen) == 25


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "decision=x", "min_score=x", "since=yesterday",
                                   "since=2026-01-01T00:00:00", "before=99999999999999999999999",
                                   "min_score=99999999999999999999999", "reason=x", "user=%00", "user=a%00b"])
def test_odd_filters_are_refused(eva, query):
    assert eva.get(f"/analyst/logins?{query}").status_code == 422


# --- one incident ---

def test_an_incident_explains_itself(eva, browser):
    browser(ABROAD).login()
    incident = eva.get("/analyst/logins/3").json()
    assert incident["reasons"] == [
        {"code": "NEW_COUNTRY", "points": 40, "text": "First login from this country"},
        {"code": "NEW_NETWORK", "points": 15, "text": "First login through this network provider"},
        {"code": "NEW_IP", "points": 10, "text": "First login from this IP address"}]
    assert (incident["score"], incident["threshold"], incident["rules_version"]) == (65, 45, "1.0.0")
    assert incident["earlier_logins"] == 1
    assert incident["compared"]["country"] == {"this_login": "BR", "usual": [{"value": "NO", "share": 1.0}]}
    assert incident["compared"]["device"] == {"this_login": "desktop",
                                              "usual": [{"value": "desktop", "share": 1.0}]}
    assert incident["providers"] == {"100": "Home Net", "300": "<b>Abroad</b> Net"}
    block = datetime.fromisoformat(incident["at"]).astimezone(UTC).hour // 6
    assert incident["compared"]["part_of_day_utc"]["this_login"] == \
        ["00:00-06:00", "06:00-12:00", "12:00-18:00", "18:00-24:00"][block]


def outcome(analyst, login_id):
    """How a login ended. The panel, the table and the table's filter must always say the same."""
    panel = analyst.get(f"/analyst/logins/{login_id}").json()["outcome"]
    table = {row["id"]: row["outcome"] for row in analyst.get("/analyst/logins").json()["logins"]}
    assert panel == table[login_id]
    for one in ("waiting_for_code", "code_expired", "succeeded", "blocked"):
        assert (login_id in ids(analyst.get(f"/analyst/logins?outcome={one}"))) == (one == panel), one
    return panel


def test_a_login_waits_only_while_its_code_can_be_entered(eva, risky, db):
    risky()   # 3
    assert outcome(eva, 3) == "waiting_for_code"
    db.execute("UPDATE login_attempts SET at = now() - interval '4 minutes 50 seconds' WHERE id = 3")
    assert outcome(eva, 3) == "waiting_for_code"
    db.execute("UPDATE login_attempts SET at = now() - interval '5 minutes' WHERE id = 3")
    assert outcome(eva, 3) == "code_expired"


def test_after_the_right_code_a_login_never_reads_as_expired(eva, ann, risky, db):
    assert enter(risky(), ann.now()).status_code == 200
    assert outcome(eva, 3) == "succeeded"
    db.execute("UPDATE login_attempts SET at = at - interval '1 hour' WHERE id = 3")
    assert outcome(eva, 3) == "succeeded"


def test_a_locked_account_waits_for_no_code(eva, ann, risky, db):
    risky()   # 3, left open in another browser
    guessing = risky()   # 4
    for _ in range(5):
        enter(guessing, wrong(ann))
    assert (outcome(eva, 3), outcome(eva, 4)) == ("code_expired", "blocked")
    db.execute("UPDATE login_attempts SET at = at - interval '1 hour' WHERE id = 4")
    assert outcome(eva, 4) == "blocked"


def test_a_takeover_verdict_ends_the_wait_but_not_for_later_logins(eva, ann, risky):
    risky()   # 3
    other = risky()   # 4
    judge(eva, 3, "takeover")
    assert enter(other, ann.now()).status_code == 401
    assert (outcome(eva, 3), outcome(eva, 4)) == ("code_expired", "code_expired")
    risky()   # 5
    assert outcome(eva, 5) == "waiting_for_code"


def test_a_first_login_and_an_unknown_user_say_so(eva, browser):
    first = eva.get("/analyst/logins/1").json()
    assert first["no_history"] is True and first["earlier_logins"] == 0
    assert first["compared"]["country"]["usual"] == []
    browser().login("nobody", "wrong")
    unknown = eva.get("/analyst/logins/3").json()
    assert unknown["user"] is None and unknown["earlier_logins"] == 0


def test_the_usual_pattern_uses_only_earlier_logins(eva, browser, db):
    browser(CAFE).login()
    assert eva.get("/analyst/logins/3").json()["compared"]["ip"]["usual"] == [{"value": HOME, "share": 1.0}]
    assert eva.get("/analyst/logins/1").json()["earlier_logins"] == 0


def test_a_missing_incident(eva):
    assert eva.get("/analyst/logins/999").status_code == 404
    assert judge(eva, 999, "takeover").status_code == 404
    assert eva.change("/analyst/users/999/unlock", {"note": "x"}).status_code == 404


def test_replies_hold_no_secrets(eva, ann, db):
    [(password_hash, secret)] = db.execute("SELECT password_hash, totp_secret FROM users WHERE id = 1").fetchall()
    text = eva.get("/analyst/logins").text + eva.get("/analyst/logins/1").text
    assert not any(s in text for s in (password_hash, secret, ann.secret, "totp", "password_hash"))


# --- verdicts ---

def test_takeover_leaves_the_history_and_a_correction_brings_it_back(eva, ann, browser, db):
    thief = browser(ABROAD)
    thief.challenge = thief.login().json()["challenge_id"]
    enter(thief, ann.now())
    original = attempts(db)[2]["trusted_at"]
    assert browser(ABROAD).login().json()["status"] == "signed_in"   # 4: known by now, scores 0

    for login_id in (3, 4):
        assert judge(eva, login_id, "takeover").status_code == 200
    assert browser(ABROAD).login().json()["status"] == "code_needed"
    assert attempts(db)[-1]["score"] == 65

    assert judge(eva, 3, "real_user", "it was a holiday").status_code == 200
    assert attempts(db)[2]["trusted_at"] == original
    assert browser(ABROAD).login().json()["status"] == "signed_in"
    assert attempts(db)[-1]["score"] == 0

    log = eva.get("/analyst/logins/3").json()["log"]
    assert [(e["analyst"], e["action"], e["old_verdict"], e["new_verdict"], e["note"]) for e in log] == [
        ("eva", "verdict", None, "takeover", "called the user"),
        ("eva", "verdict", "takeover", "real_user", "it was a holiday")]
    assert log[0]["at"] < log[1]["at"]


def test_takeover_ends_sessions_and_pending_challenges_of_that_user_only(eva, ann, browser):
    inside, waiting = browser(), browser(ABROAD)
    inside.login()
    waiting.challenge = waiting.login().json()["challenge_id"]
    judge(eva, 1, "real_user")
    assert inside.get("/auth/me").status_code == 200
    judge(eva, 1, "takeover")
    assert inside.get("/auth/me").status_code == 401
    assert enter(waiting, ann.now()).status_code == 401
    assert eva.get("/auth/me").status_code == 200


def test_a_verdict_never_makes_an_unfinished_login_trusted(eva, browser, db):
    browser(ABROAD).login()
    browser().login(password="wrong")
    for login_id in (3, 4):
        assert judge(eva, login_id, "real_user").status_code == 200
    assert [a["trusted_at"] for a in attempts(db)[2:]] == [None, None]


@pytest.mark.parametrize("body", [{"verdict": "maybe", "note": "x"}, {"verdict": "takeover"},
                                  {"verdict": "takeover", "note": "  "}, {"verdict": "takeover", "note": "x" * 2001},
                                  {"verdict": "takeover", "note": "a\x00b"},
                                  {"verdict": "takeover", "note": "x", "analyst": "ann"}])
def test_odd_verdicts_are_refused(eva, body):
    assert eva.change("/analyst/logins/1/verdict", body).status_code == 422


def test_a_login_without_an_account_gets_no_verdict(eva, browser):
    browser().login("nobody", "wrong")
    assert judge(eva, 3, "takeover").status_code == 409


# --- unlocking ---

def test_unlock(eva, ann, browser, db):
    one = browser(ABROAD)
    one.challenge = one.login().json()["challenge_id"]
    for _ in range(5):
        enter(one, wrong(ann))
    assert browser().login().status_code == 403
    assert eva.get("/analyst/logins/3").json()["locked_until"]
    assert eva.change("/analyst/users/1/unlock", {"note": "spoke on the phone"}).status_code == 200
    assert browser().login().json()["status"] == "signed_in"
    [entry] = eva.get("/analyst/logins/3").json()["log"]
    assert (entry["analyst"], entry["action"], entry["note"]) == ("eva", "unlock", "spoke on the phone")
    assert eva.change("/analyst/users/1/unlock", {"note": "again"}).status_code == 409


def test_an_analyst_cannot_judge_or_unlock_themselves(eva, ann, add_user, browser, db):  # noqa: F811
    own, others = (db.execute("SELECT max(id) FROM login_attempts WHERE user_id = (SELECT id FROM users WHERE name = %s)",
                              [name]).fetchone()[0] for name in ("eva", "ann"))
    eva_id = db.execute("UPDATE users SET locked_until = now() + interval '5 minutes' WHERE name = 'eva' RETURNING id").fetchone()[0]
    assert (eva.get(f"/analyst/logins/{own}").json()["own"], eva.get(f"/analyst/logins/{others}").json()["own"]) == (True, False)
    for verdict in ("real_user", "takeover"):
        reply = judge(eva, own, verdict)
        assert (reply.status_code, reply.json()["detail"]) == (403, "Another analyst has to do this for your own account.")
    assert eva.change(f"/analyst/users/{eva_id}/unlock", {"note": "me"}).status_code == 403
    assert db.execute("SELECT count(*) FROM analyst_log").fetchone() == (0,)
    assert eva.get("/auth/me").status_code == 200

    codes = add_user("max", role="analyst")
    other = browser(CAFE)
    challenge = other.login("max").json()["challenge_id"]
    csrf = other.post("/auth/mfa", json={"challenge_id": challenge, "code": codes.now()}).json()["csrf_token"]
    for path, body in ((f"logins/{own}/verdict", {"verdict": "real_user", "note": "x"}), (f"users/{eva_id}/unlock", {"note": "x"})):
        assert other.post(f"/analyst/{path}", json=body, headers={"X-CSRF-Token": csrf}).status_code == 200


# --- demo visitors as analysts ---

def decide(visitor, login_id, verdict="takeover", note="not them", **headers):
    return visitor.post(f"/analyst/logins/{login_id}/verdict", json={"verdict": verdict, "note": note},
                        headers={"X-CSRF-Token": visitor.me["csrf_token"]} | headers)


def test_a_visitor_sees_and_judges_only_their_own_logins(ann, demo_app, db):  # noqa: F811
    one, two = Visitor(demo_app), Visitor(demo_app)
    mine, theirs = (v.run("copied_device").json()["login_id"] for v in (one, two))
    missing = one.get("/analyst/logins/999999")
    for other in (theirs, 1):   # another visitor's login, and ann's from normal mode
        reply = one.get(f"/analyst/logins/{other}")
        assert (reply.status_code, reply.json()) == (404, missing.json())
        assert decide(one, other).status_code == 404
        assert ids(one.get(f"/analyst/logins?before={other}")) == []
    assert {row["user"] for row in one.get("/analyst/logins?limit=100").json()["logins"]} == {one.me["user"]}
    assert ids(one.get("/analyst/logins?user=" + two.me["user"])) == []
    assert Browser(demo_app).get("/analyst/logins").status_code == 401
    assert db.execute("SELECT count(*) FROM analyst_log").fetchone() == (0,)

    assert decide(one, mine).status_code == 200
    [entry] = one.get(f"/analyst/logins/{mine}").json()["log"]
    assert (entry["analyst"], entry["new_verdict"], entry["note"]) == \
        (one.me["user"] + "-analyst", "takeover", "not them")


def test_a_visitor_needs_their_own_csrf_token(demo_app, db):  # noqa: F811
    one, two = Visitor(demo_app), Visitor(demo_app)
    reply = one.run("usual").json()
    for token in ("", "x", two.me["csrf_token"], reply["csrf_token"]):
        assert decide(one, reply["login_id"], **{"X-CSRF-Token": token}).status_code == 403
    assert decide(one, reply["login_id"], Origin="https://evil.example").status_code == 403
    assert db.execute("SELECT count(*) FROM analyst_log").fetchone() == (0,)


def test_a_demo_takeover_ends_the_session_and_leaves_the_history(demo_app, db, store):  # noqa: F811
    one, two = Visitor(demo_app), Visitor(demo_app)
    mine, _ = one.run("copied_device").json()["login_id"], two.run("usual")
    assert one.get("/auth/me").status_code == 200 and attempts(db)[-2]["trusted_at"]
    decide(one, mine)
    assert one.get("/auth/me").status_code == 401 and two.get("/auth/me").status_code == 200
    assert db.execute("SELECT trusted_at FROM login_attempts WHERE id = %s", [mine]).fetchone() == (None,)
    decide(one, mine, "real_user")
    assert db.execute("SELECT trusted_at IS NOT NULL FROM login_attempts WHERE id = %s", [mine]).fetchone() == (True,)
    # And no verdict changes what the next scenarios give.
    for scenario in EXPECTED:
        store.delete(*store.keys("limit:*"))
        assert one.finish(scenario, db) == EXPECTED[scenario]


def test_the_starting_logins_are_read_only(demo_app):  # noqa: F811
    one = Visitor(demo_app)
    mine = one.run("usual").json()["login_id"]
    starting = ids(one.get("/analyst/logins?starting=true&limit=100"))
    assert len(starting) == 40 and ids(one.get("/analyst/logins?starting=false")) == [mine]
    assert one.get(f"/analyst/logins/{starting[0]}").json()["read_only"] is True
    assert one.get(f"/analyst/logins/{mine}").json()["read_only"] is False
    assert decide(one, starting[0]).status_code == 403
    assert one.post("/analyst/users/1/unlock", json={"note": "x"},
                    headers={"X-CSRF-Token": one.me["csrf_token"]}).status_code == 404


def test_an_expired_visitor_goes_with_their_verdicts_and_nobody_elses(demo_app, db, monkeypatch):  # noqa: F811
    visitors = []
    for lifetime in (timedelta(seconds=3), demo.LIFETIME):
        monkeypatch.setattr(demo, "LIFETIME", lifetime)
        visitors.append(Visitor(demo_app))
        assert decide(visitors[-1], visitors[-1].run("copied_device").json()["login_id"]).status_code == 200
    old, new = visitors
    db.execute("SELECT pg_sleep_until((SELECT min(expires_at) FROM users))")
    demo.delete_expired(demo_app.state.context.pool)
    assert db.execute("SELECT DISTINCT u.name FROM analyst_log l JOIN users u ON u.id = l.user_id").fetchall() == \
        [(new.me["user"],)]
    assert old.get("/analyst/logins").status_code == 401 and new.get("/analyst/logins").status_code == 200


def test_the_timeline_facts_of_a_login(eva, browser):
    for _ in range(2):
        browser(ABROAD).login(password="wrong")   # 3, 4
    browser(ABROAD).login()                       # 5
    browser().login(password="wrong")             # 6
    now = eva.get("/analyst/logins/5").json()
    assert now["last_usual_login"] == eva.get("/analyst/logins/1").json()["completed_at"]
    first, last = (eva.get(f"/analyst/logins/{i}").json()["at"] for i in (3, 4))
    assert now["wrong_passwords_before"] == {"count": 2, "first": first, "last": last}
    assert eva.get("/analyst/logins/6").json()["wrong_passwords_before"]["count"] == 0
    assert now["read_only"] is False and now["sample"] is False


def test_a_normal_analyst_sees_no_demo_data(eva, demo_app):  # noqa: F811
    Visitor(demo_app).run("copied_device")
    assert ids(eva.get("/analyst/logins")) == [2, 1]
    assert eva.get("/analyst/logins/10").status_code == 404
    assert judge(eva, 10, "takeover").status_code == 404


# --- week 3 results ---

def test_week_3_results_are_served_as_saved_and_read_only(eva, demo_app):  # noqa: F811
    results = eva.get("/analyst/results/week3").json()
    assert Browser(demo_app).get("/analyst/results/week3").json() == results   # without being a visitor
    assert results == json.loads(Path("reports/week3_results.json").read_text(encoding="utf-8"))
    rules = results["test_period"]["methods"]["rules"]["real_takeovers"]["with_history"]
    assert (rules["caught"], rules["of"]) == (9, 11)
    assert results["walk_forward"]["pooled"]["rules"]["with_history"]["caught"] == 47
    for method in ("POST", "PUT", "DELETE"):
        assert eva.request(method, "/analyst/results/week3").status_code == 405


def test_the_cutoff_preview_is_served_as_saved_and_changes_nothing(eva, demo_app):  # noqa: F811
    saved = json.loads(Path("reports/cutoffs.json").read_text(encoding="utf-8"))
    assert eva.get("/analyst/results/cutoffs").json() == saved
    assert Browser(demo_app).get("/analyst/results/cutoffs").json() == saved
    assert saved["live_cutoff"] == eva.get("/analyst/logins/1").json()["threshold"] == 45
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert eva.request(method, "/analyst/results/cutoffs").status_code == 405
    assert eva.get("/analyst/results/other").status_code == 422


@pytest.mark.skipif(not Path("data/processed/test/final.json").exists(), reason="needs the week 3 run")
def test_the_committed_results_equal_the_original_run():
    saved = json.loads(Path("reports/week3_results.json").read_text(encoding="utf-8"))
    for part, source in (("test_period", "test/final.json"), ("walk_forward", "walkforward/walkforward.json")):
        assert saved[part] == json.loads(Path("data/processed", source).read_text(encoding="utf-8"))
