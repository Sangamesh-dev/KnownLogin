from collections import Counter

import pytest
from test_analyst import decide, ids
from test_demo import Visitor, demo_app  # noqa: F401

from knownlogin_api import demo, samples

USERS = dict(samples.USERS)   # the other tests run without samples


@pytest.fixture
def with_samples(demo_app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(samples, "USERS", USERS)
    samples.add_if_missing(demo_app.state.context)
    return demo_app


def test_samples_show_every_kind_of_decision_with_real_scores(with_samples):
    rows = Visitor(with_samples).get("/analyst/logins?starting=false&limit=100").json()["logins"]
    assert all(row["sample"] and row["user"].startswith("sample-") for row in rows)
    assert {(row["user"], row["score"], row["outcome"]) for row in rows if row["score"] or row["score"] is None} == {
        ("sample-ada", 65, "succeeded"), ("sample-bo", 25, "succeeded"), ("sample-bo", None, "wrong_password"),
        ("sample-chen", 100, "waiting_for_code"), ("sample-dina", 35, "succeeded"),
        ("sample-dina", 15, "succeeded"), ("sample-emil", None, "wrong_password"),
        ("sample-emil", 50, "waiting_for_code"), ("sample-fay", 5, "succeeded")}
    assert len(rows) == 32


def test_sample_times_look_natural_and_every_provider_has_a_name(with_samples):
    one = Visitor(with_samples)
    rows = one.get("/analyst/logins?limit=100").json()["logins"]
    clocks = Counter(row["at"][14:19] for row in rows if row["sample"])   # minutes and seconds
    seconds = Counter(clock[3:] for clock in clocks)
    assert clocks.most_common(1)[0][1] <= 2 and seconds.most_common(1)[0][1] <= 8
    for row in rows[::7]:
        assert one.get(f"/analyst/logins/{row['id']}").json()["providers"].get(str(row["asn"]))


def test_nobody_can_change_a_sample(with_samples, db):
    one = Visitor(with_samples)
    for login_id in ids(one.get("/analyst/logins?limit=100"))[::9]:
        assert one.get(f"/analyst/logins/{login_id}").json()["read_only"] is True
        assert decide(one, login_id).status_code == 403
    assert one.login("sample-ada", one.me["password"], scenario="usual").status_code == 401
    assert db.execute("SELECT count(*) FROM analyst_log").fetchone() == (0,)


def test_samples_are_made_once_and_again_after_a_day(with_samples, db):
    ctx, count = with_samples.state.context, "SELECT count(*), min(id) FROM users WHERE sample"
    before = db.execute(count).fetchone()
    demo.tidy(ctx)
    assert db.execute(count).fetchone() == before
    db.execute("UPDATE users SET expires_at = now() WHERE sample")
    demo.tidy(ctx)
    after = db.execute(count).fetchone()
    assert after[0] == before[0] and after[1] > before[1]


def test_samples_do_not_use_up_places_for_visitors(with_samples, monkeypatch):
    monkeypatch.setattr(demo, "MAX_VISITORS", 1)
    Visitor(with_samples)
