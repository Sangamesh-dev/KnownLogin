"""Download, delete and sign out everywhere: only for the own account, and only with password and code."""

import json

import pytest
from conftest import ABROAD, CAFE, HOME, PASSWORD
from test_analyst import eva  # noqa: F401
from test_demo import demo_app  # noqa: F401
from test_login import attempts
from test_mfa import risky, wrong  # noqa: F401

PATHS = ("/account/download", "/account/delete")


def proof(codes, **other):
    return {"password": PASSWORD, "code": codes.now()} | other


@pytest.fixture
def bob(add_user, browser):
    codes = add_user("bob")
    one = browser(CAFE)
    one.login("bob")
    return codes, one


def rows(db, name):
    return db.execute("""SELECT to_jsonb(u), (SELECT jsonb_agg(to_jsonb(a) ORDER BY a.id) FROM login_attempts a
                         WHERE a.user_id = u.id) FROM users u WHERE name = %s""", [name]).fetchone()


# --- download ---

def test_the_download_holds_the_own_data_in_plain_words(ann, bob, eva, risky, browser, db):  # noqa: F811
    risky()
    login = attempts(db)[-1]["id"]
    eva.change(f"/analyst/logins/{login}/verdict", {"verdict": "takeover", "note": "65 points, called ann's boss"})
    browser().login(password="wrong")
    one = browser()
    one.login()
    reply = one.change("/account/download", proof(ann))
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    assert reply.headers["Content-Disposition"] == 'attachment; filename="knownlogin-data.json"'
    data = reply.json()
    assert data["account"]["name"] == "ann" and data["account"]["has_logged_in"] is True
    assert len(data["logins"]) == len(rows(db, "ann")[1]) == 4
    first, strange, mistyped, _ = data["logins"]
    assert (first["ip"], first["country"], first["decision"]) == (HOME, "NO", "Allowed without a code")
    assert first["reasons"] == ["There were no earlier logins to compare with"]
    assert strange["reasons"] == ["First login from this country", "First login through this network provider",
                                  "First login from this IP address"]
    assert (strange["ip"], strange["decision"], strange["judged_as"]) == (ABROAD, "A code was needed", "Takeover")
    assert mistyped["outcome"] == "The password was wrong"
    [action] = data["actions_of_analysts"]
    assert (action["action"], action["new_verdict"]) == ("An analyst judged a login", "Takeover")


def test_the_download_shows_no_points_secrets_or_other_people(ann, bob, eva, risky, browser, db):  # noqa: F811
    risky()
    eva.change(f"/analyst/logins/{attempts(db)[-1]['id']}/verdict", {"verdict": "takeover", "note": "65 points"})
    one = browser()
    one.login()
    text = one.change("/account/download", proof(ann)).text
    saved, logins = rows(db, "ann")
    for hidden in (saved["password_hash"], saved["totp_secret"], ann.secret, PASSWORD, "eva", "bob", CAFE, "65 points",
                   "NEW_COUNTRY", "_share", "features", "rules_version", '"score"', "threshold"):
        assert hidden not in text, hidden
    assert not {"score", "features", "id", "user_id"} & set(json.loads(text)["logins"][0])


# --- deletion ---

def test_deletion_removes_the_account_everywhere_and_nobody_else(ann, bob, eva, risky, browser, db, store):  # noqa: F811
    risky()
    eva.change(f"/analyst/logins/{attempts(db)[-1]['id']}/verdict", {"verdict": "real_user", "note": "ann is fine"})
    number = rows(db, "ann")[0]["id"]
    others = rows(db, "bob"), rows(db, "eva")
    here, there, waiting = browser(), browser(), risky()
    for one in (here, there):
        assert one.login().json()["status"] == "signed_in"
    reply = here.change("/account/delete", proof(ann))
    assert reply.status_code == 204 and "__Host-session" not in here.cookies
    assert rows(db, "ann") is None and (rows(db, "bob"), rows(db, "eva")) == others
    assert not [one for one in attempts(db) if one["user_id"] in (number, None)]
    assert db.execute("SELECT user_id, attempt_id, note, new_verdict FROM analyst_log").fetchall() == [
        (None, None, "", "real_user")]
    for one in (here, there):
        assert one.get("/auth/me").status_code == 401
    assert waiting.post("/auth/mfa", json={"challenge_id": waiting.challenge, "code": ann.at(0)}).status_code == 401
    assert browser().login().json() == browser().login("nobody").json() == {"detail": "Wrong name or password."}
    # What Redis still holds has no name in it and ends on its own.
    left = [store.get(key) for key in store.scan_iter("*")]
    assert "ann" not in str(left) and all(0 < store.ttl(key) <= 1800 for key in store.scan_iter("*"))


def test_an_analyst_cannot_delete_their_own_account(add_user, browser, db):
    codes = add_user("max", "analyst")
    desk = browser()
    desk.challenge = desk.login("max").json()["challenge_id"]
    assert desk.post("/auth/mfa", json={"challenge_id": desk.challenge, "code": codes.now()}).status_code == 200
    db.execute("UPDATE users SET totp_last_step = 0")
    before = rows(db, "max")
    reply = desk.change("/account/delete", proof(codes))
    assert reply.status_code == 409 and reply.json()["detail"] == "Analysts cannot delete their own account."
    assert rows(db, "max") == before
    assert desk.change("/account/download", proof(codes)).status_code == 200


def test_the_hourly_limit_is_explained_and_nothing_is_lost(ann, browser, db):
    db.execute("UPDATE limits SET deletions_per_hour = 1")
    db.execute("UPDATE account_deletions SET times = ARRAY[now()]")
    one = browser()
    one.login()
    before = rows(db, "ann")
    reply = one.change("/account/delete", proof(ann))
    assert reply.status_code == 409 and reply.json()["detail"] == "Too many accounts were deleted in the last hour."
    assert rows(db, "ann") == before and one.get("/auth/me").status_code == 200


# --- password, code and whose account ---

@pytest.mark.parametrize("path", PATHS)
def test_both_need_the_right_password_and_code(ann, bob, browser, db, path):  # noqa: F811
    one = browser()
    one.login()
    before = rows(db, "ann")[1], rows(db, "bob")
    replies = [one.change(path, body) for body in (
        proof(ann, password="wrong password"), {"password": PASSWORD, "code": wrong(ann)}, proof(bob[0]))]
    assert {(r.status_code, r.json()["detail"]) for r in replies} == {(400, "Wrong password or code.")}
    for body in ({}, {"password": PASSWORD}, {"code": ann.now()}, proof(ann, code="12345"), proof(ann, user_id=2),
                 proof(ann, name="bob")):
        assert one.change(path, body).status_code == 422
    assert one.post(path, json=proof(ann)).status_code == 403   # no CSRF token
    assert browser().post(path, json=proof(ann)).status_code == 401
    token = {"X-CSRF-Token": one.get("/auth/me").json()["csrf_token"]}
    assert one.post(path, json=proof(ann), headers=token | {"Origin": "https://evil.example"}).status_code == 403
    assert (rows(db, "ann")[1], rows(db, "bob")) == before


@pytest.mark.parametrize("path", PATHS)
def test_nobody_reaches_the_data_of_another_user(ann, bob, browser, db, path):  # noqa: F811
    """Bob knows Ann's password and code, but he is signed in as Bob."""
    codes, one = bob
    ann_before = rows(db, "ann")
    db.execute("UPDATE users SET password_hash = (SELECT password_hash FROM users WHERE name = 'ann')")
    ann_before[0]["password_hash"] = rows(db, "ann")[0]["password_hash"]
    assert one.change(path, proof(ann)).status_code == 400
    for more in ("?user_id=1", "?name=ann", "/1", "/ann"):
        assert one.change(path + more, proof(ann)).status_code in (400, 404)
    reply = one.change(path, proof(codes))
    assert reply.is_success and HOME not in reply.text and '"ann"' not in reply.text
    assert rows(db, "ann") == ann_before


@pytest.mark.parametrize("path", PATHS)
def test_wrong_codes_lock_and_a_code_works_once(ann, browser, db, path):  # noqa: F811
    one = browser()
    one.login()
    replies = [one.change(path, {"password": PASSWORD, "code": wrong(ann)}).status_code for _ in range(5)]
    assert replies == [400, 400, 400, 400, 403]
    assert one.change(path, proof(ann)).status_code == 403 and browser().login().status_code == 403
    db.execute("UPDATE users SET locked_until = NULL")
    code = proof(ann)
    assert one.change("/account/download", code).status_code == 200
    assert one.change(path, code).status_code == 400


def test_guessing_the_password_is_limited(ann, browser):
    one = browser()
    one.login()
    replies = [one.change("/account/download", proof(ann, password="wrong")).status_code for _ in range(11)]
    assert replies == [400] * 10 + [429]


# --- sign out everywhere ---

def test_sign_out_everywhere_ends_only_the_own_sessions(ann, bob, risky, browser):  # noqa: F811
    here, there, waiting = browser(), browser(), risky()
    for one in (here, there):
        one.login()
    assert here.post("/account/sign-out-everywhere").status_code == 403   # no CSRF token
    assert there.get("/auth/me").status_code == 200
    assert here.change("/account/sign-out-everywhere").status_code == 204
    assert [one.get("/auth/me").status_code for one in (here, there, bob[1])] == [401, 401, 200]
    assert waiting.post("/auth/mfa", json={"challenge_id": waiting.challenge, "code": ann.now()}).status_code == 401
    assert browser().login().json()["status"] == "signed_in"


def test_the_demo_has_none_of_this(demo_app):  # noqa: F811
    from conftest import Browser
    one = Browser(demo_app)
    for path in (*PATHS, "/account/sign-out-everywhere"):
        assert one.post(path, json={"password": "x", "code": "123456"}).status_code == 404
