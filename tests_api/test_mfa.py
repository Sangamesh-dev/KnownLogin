import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import psycopg
import pytest
from conftest import ABROAD, CAFE, CHROME, HOME, Browser
from test_login import attempts


@pytest.fixture
def risky(ann, browser):
    """Start a login from abroad. Returns the browser, which then holds the challenge."""
    def start(ip=ABROAD):
        one = browser(ip)
        one.challenge = one.login().json()["challenge_id"]
        return one
    return start


def enter(one, code, challenge=None):
    return one.post("/auth/mfa", json={"challenge_id": challenge or one.challenge, "code": code})


def wrong(codes):
    """A code that is not valid now, just before or just after."""
    now = codes.timecode(datetime.now())
    good = {codes.generate_otp(now + n) for n in range(-2, 3)}
    return next(code for code in ("000000", "111111", "222222", "333333", "444444", "555555") if code not in good)


def forget_used_codes(db):
    """As if 30 seconds had passed, so the current code may be used again."""
    db.execute("UPDATE users SET totp_last_step = 0")


# --- the normal way ---

def test_the_right_code_signs_in_and_only_then_the_login_is_trusted(ann, risky, db):
    one = risky()
    assert attempts(db)[-1]["trusted_at"] is None
    reply = enter(one, ann.now())
    assert reply.json()["status"] == "signed_in" and one.get("/auth/me").status_code == 200
    saved = attempts(db)[-1]
    assert (saved["decision"], saved["outcome"], saved["score"]) == ("challenge", "succeeded", 65)
    # It counts from the moment the code was accepted, not from the password.
    assert saved["trusted_at"] == saved["completed_at"] > saved["at"]


def test_a_place_confirmed_with_a_code_is_known_next_time(ann, risky, browser, db):
    enter(risky(), ann.now())
    assert browser(ABROAD).login().json()["status"] == "signed_in"
    assert attempts(db)[-1]["score"] == 0


def test_a_login_that_fails_the_code_never_becomes_trusted(ann, risky, db):
    one = risky()
    for _ in range(4):
        assert enter(one, wrong(ann)).status_code == 401
    assert one.get("/auth/me").status_code == 401
    again = risky()   # the password alone from the same place is still just as risky
    assert again.challenge and attempts(db)[-1]["score"] == 65
    assert db.execute("SELECT count(*) FROM login_attempts WHERE trusted_at IS NOT NULL").fetchone() == (1,)


# --- expired, reused or stolen ---

def test_an_expired_challenge_fails(ann, risky, store):
    one = risky()
    [key] = store.keys("challenge:*")
    assert 0 < store.ttl(key) <= 300
    store.pexpire(key, 1)
    while store.exists(key):
        pass
    assert enter(one, ann.now()).status_code == 401


def test_a_challenge_works_once(ann, risky, db, store):
    one = risky()
    [key] = store.keys("challenge:*")
    copy, cookie = store.get(key), one.cookies["__Host-challenge"]
    assert enter(one, ann.now()).status_code == 200
    forget_used_codes(db)
    one.cookies.set("__Host-challenge", cookie, domain="testserver.local")
    assert enter(one, ann.now()).status_code == 401
    store.set(key, copy)   # even if Redis still had it, the database knows it is done
    assert enter(one, ann.now()).status_code == 401


def test_a_code_works_once_even_on_another_challenge(ann, risky):
    first, second, code = risky(), risky(), ann.now()
    assert enter(first, code).status_code == 200
    assert enter(second, code).status_code == 401


def test_a_stolen_challenge_id_is_useless_in_another_browser(ann, risky, browser, db):
    one, thief = risky(), browser(ABROAD)
    assert enter(thief, ann.now(), one.challenge).status_code == 401
    other = risky()   # has a cookie, but for its own challenge
    assert enter(other, ann.now(), one.challenge).status_code == 401
    # Strangers must not be able to use up the tries of the real user.
    assert db.execute("SELECT wrong_code_times FROM users").fetchone() == ([],)
    assert enter(one, ann.now()).status_code == 200


def test_a_challenge_completes_only_its_own_login(ann, risky, db):
    first, second = risky(), risky()
    assert enter(second, ann.now()).status_code == 200
    assert [a["outcome"] for a in attempts(db)[-2:]] == ["waiting_for_code", "succeeded"]
    assert first.get("/auth/me").status_code == 401


def test_a_challenge_ends_when_the_user_is_told_to_leave(ann, risky, db):
    one = risky()
    db.execute("UPDATE users SET session_version = session_version + 1")
    assert enter(one, ann.now()).status_code == 401


@pytest.mark.parametrize("code", ["", "12345", "1234567", "abcdef", "\uff11\uff12\uff13\uff14\uff15\uff16", "12345\n", 123456])
def test_odd_codes_are_refused_and_cost_no_try(ann, risky, db, code):
    assert enter(risky(), code).status_code == 422
    assert db.execute("SELECT wrong_code_times FROM users").fetchone() == ([],)


# --- the lock ---

def test_five_wrong_codes_lock_every_new_login(ann, risky, browser, db):
    inside = browser()
    inside.login()
    one, other = risky(), risky()   # wrong codes add up over several challenges
    replies = [enter(one, wrong(ann)).status_code for _ in range(3)]
    replies += [enter(other, wrong(ann)).status_code for _ in range(2)]
    assert replies == [401, 401, 401, 401, 403]
    assert (attempts(db)[-1]["decision"], attempts(db)[-1]["outcome"]) == ("block", "blocked")

    assert enter(one, ann.now()).status_code == 403          # even with the right code
    home = browser().login()                                 # even from home
    assert home.status_code == 403 and not home.cookies
    saved = attempts(db)[-1]
    assert (saved["decision"], saved["outcome"], saved["score"]) == ("block", "blocked", 0)
    assert saved["trusted_at"] is None and saved["failed_at"] is None
    assert browser().login(password="wrong").status_code == 401   # tells a stranger nothing
    assert inside.get("/auth/me").status_code == 200              # does not throw out the real user

    left = db.execute("SELECT extract(epoch FROM locked_until - now()) FROM users").fetchone()[0]
    assert 14 * 60 < left <= 15 * 60
    db.execute("UPDATE users SET locked_until = now()")
    assert browser().login().json()["status"] == "signed_in"


def test_old_wrong_codes_do_not_count(ann, risky, db):
    one = risky()
    for _ in range(4):
        enter(one, wrong(ann))
    db.execute("""UPDATE users SET wrong_code_times =
                  (SELECT array_agg(t - interval '15 minutes') FROM unnest(wrong_code_times) t)""")
    assert [enter(one, wrong(ann)).status_code for _ in range(5)] == [401] * 4 + [403]


def test_a_right_code_clears_the_wrong_ones(ann, risky, db):
    one = risky()
    for _ in range(4):
        enter(one, wrong(ann))
    assert enter(one, ann.now()).status_code == 200
    assert db.execute("SELECT wrong_code_times FROM users").fetchone() == ([],)


def test_a_right_code_ends_an_old_lock(ann, risky, db):
    db.execute("UPDATE users SET locked_until = now()")   # over, but still saved
    assert enter(risky(), ann.now()).status_code == 200
    assert db.execute("SELECT locked_until FROM users").fetchone() == (None,)


def test_too_many_codes_from_one_address(app, store):
    one = Browser(app, CAFE)
    replies = [enter(one, "123456", "x" * 43).status_code for _ in range(21)]
    assert replies == [401] * 20 + [429]


# --- at the same time ---

def at_once(jobs):
    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(lambda job: job(), jobs))


def test_simultaneous_logins_each_see_the_ones_before(ann, app, db):
    replies = at_once([lambda n=n: Browser(app, HOME, CHROME).login() for n in range(8)])
    assert [r.json()["status"] for r in replies] == ["signed_in"] * 8
    rows = attempts(db)
    assert [row["features"]["prior_successes"] for row in rows] == list(range(9))
    times = [row["trusted_at"] for row in rows]
    assert times == sorted(set(times))


def test_one_code_sent_to_two_challenges_at_once_works_once(ann, risky, db):
    for _ in range(3):
        db.execute("DELETE FROM login_attempts WHERE id > 1")
        forget_used_codes(db)
        browsers, code = [risky(), risky()], ann.now()
        replies = at_once([lambda one=one: enter(one, code).status_code for one in browsers])
        assert sorted(replies) == [200, 401]


def test_one_challenge_used_twice_at_once_works_once(ann, risky, db):
    one, code = risky(), ann.now()
    copy = Browser(one.app, ABROAD)
    copy.cookies.update(one.cookies)
    replies = at_once([lambda b=b: enter(b, code, one.challenge).status_code for b in (one, copy)])
    assert sorted(replies) == [200, 401]
    assert db.execute("SELECT count(*) FROM login_attempts WHERE trusted_at IS NOT NULL").fetchone() == (2,)


def test_simultaneous_wrong_codes_cannot_outrun_the_lock(ann, risky, db):
    one, bad = risky(), wrong(ann)
    copies = [Browser(one.app, ABROAD) for _ in range(12)]
    for copy in copies:
        copy.cookies.update(one.cookies)
    replies = at_once([lambda b=b: enter(b, bad, one.challenge).status_code for b in copies])
    assert sorted(replies) == [401] * 4 + [403] * 8


def test_codes_and_secrets_never_reach_the_logs(ann, risky, caplog, db):
    caplog.set_level(logging.DEBUG)
    one, bad, code = risky(), wrong(ann), ann.now()
    enter(one, bad)
    enter(one, code)
    [(saved,)] = db.execute("SELECT totp_secret FROM users").fetchall()
    for secret in (bad, code, ann.secret, saved, one.challenge, one.cookies["__Host-session"]):
        assert json.dumps(secret)[1:-1] not in caplog.text


def test_a_login_that_waited_sees_the_login_it_waited_for(ann, browser, db):
    with psycopg.connect() as other, ThreadPoolExecutor(1) as pool:
        other.execute("SELECT 1 FROM users WHERE id = 1 FOR UPDATE")
        waiting = pool.submit(browser().login)
        while not db.execute("SELECT count(*) FROM pg_locks WHERE NOT granted").fetchone()[0]:
            assert not waiting.done()
        other.execute("""INSERT INTO login_attempts (user_id, demo, at, decision, outcome, completed_at, trusted_at)
                         SELECT 1, false, t, 'allow', 'succeeded', t, t FROM clock_timestamp() t""")
        other.commit()
        assert waiting.result().json()["status"] == "signed_in"
    assert attempts(db)[-1]["features"]["prior_successes"] == 2
