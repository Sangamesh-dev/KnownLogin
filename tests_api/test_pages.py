import re

import pytest
from conftest import Browser
from test_demo import demo_app  # noqa: F401


@pytest.mark.parametrize("path", ["/", "/logins", "/logins/12", "/results", "/how-it-works",
                                  "/how-it-works/system", "/how-it-works/rules"])
def test_every_page_has_strict_browser_rules(app, demo_app, path):  # noqa: F811
    for one in (Browser(app), Browser(demo_app)):
        reply = one.get(path)
        assert reply.status_code == 200 and "KnownLogin" in reply.text
        assert reply.headers["Cache-Control"] == "no-store"
        policy = dict(rule.split(" ", 1) for rule in reply.headers["Content-Security-Policy"].split("; "))
        assert policy.pop("default-src") == policy.pop("base-uri") == policy.pop("form-action") \
            == policy.pop("frame-ancestors") == "'none'"
        assert set(policy.values()) == {"'self'"}
        assert not re.search(r"<style|style=|\son\w+=|<script(?![^>]*\ssrc=)", reply.text)
        assert not re.search(r"(src|href)=\"(https?:)?//", reply.text)


def test_files_are_cached_but_answers_are_not(app):
    one = Browser(app)
    script = re.search(r'src="(/assets/index-[^"]+\.js)"', one.get("/").text)[1]
    assert "immutable" in one.get(script).headers["Cache-Control"]
    assert one.get(script, headers={"Accept-Encoding": "gzip"}).headers["Content-Encoding"] == "gzip"
    assert "Content-Encoding" not in one.get("/", headers={"Accept-Encoding": "gzip"}).headers
    assert one.get("/assets/nothing.js").headers["Cache-Control"] == "no-store"
    assert one.get("/mode").headers["Cache-Control"] == "no-store"
    assert "SIL OPEN FONT LICENSE" in one.get("/assets/geist-license.txt").text


@pytest.mark.parametrize("path", ["/logins/x", "/logins/0", "/nothing", "/assets/../index.html",
                                  "/assets/..%2f..%2f..%2falembic.ini", "/web/dist/index.html"])
def test_other_addresses_show_no_files(app, path):
    reply = Browser(app).get(path)
    assert reply.status_code in (404, 422) and "alembic" not in reply.text


@pytest.mark.parametrize("path", ["/nothing", "/logins/x", "/logins/0", "/analyst/nothing", "/assets/nothing.js"])
def test_people_get_a_page_for_an_unknown_address_and_scripts_get_json(app, path):
    page = Browser(app).get(path, headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    assert page.status_code == 404 and page.text == Browser(app).get("/").text
    assert page.headers["Cache-Control"] == "no-store" and "script-src 'self'" in page.headers["Content-Security-Policy"]
    data = Browser(app).get(path)
    assert data.status_code in (404, 422) and data.headers["Content-Type"] == "application/json"


def test_no_other_site_may_read_the_answers(app):
    reply = Browser(app).get("/mode", headers={"Origin": "https://evil.example"})
    assert not [name for name in reply.headers if name.startswith("access-control")]
