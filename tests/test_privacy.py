"""The privacy page and the documents say what the code does."""

import re
from pathlib import Path

PAGE = Path("web/src/pages/Privacy.tsx").read_text(encoding="utf-8")
CODE = {path.name: path.read_text(encoding="utf-8") for path in Path("src/knownlogin_api").glob("*.py")}
COMPOSE = Path("compose.yaml").read_text(encoding="utf-8")


def test_the_page_names_every_cookie_and_all_are_strict():
    cookies = set(re.findall(r'COOKIE = "([^"]+)"', "".join(CODE.values())))
    assert cookies == {"__Host-session", "__Host-challenge", "__Host-visitor"}
    assert set(re.findall(r'\["(__Host-\w+)"', PAGE)) == cookies
    # One place sets them, so there is no other cookie anywhere. walkthrough.py is a client and only reads them.
    server = "".join(text for name, text in CODE.items() if name != "walkthrough.py")
    assert server.count("response.set_cookie(") == 1 and "Set-Cookie" not in server
    assert "document.cookie" not in "".join(p.read_text(encoding="utf-8") for p in Path("web/src").rglob("*.ts*"))


def test_the_times_on_the_page_are_the_times_in_the_code():
    assert "SESSION_SECONDS = 30 * 60" in CODE["auth.py"] and '"Keeps you signed in", "30 minutes"' in PAGE
    assert "CHALLENGE_SECONDS = 5 * 60" in CODE["auth.py"] and '"5 minutes"' in PAGE
    assert "LIFETIME = timedelta(hours=1)" in CODE["demo.py"] and '"1 hour"' in PAGE
    assert "most: int, seconds: int = 60" in CODE["tokens.py"] and '"1 minute"' in PAGE
    assert "MAX_AGE_DAYS = 14" in CODE["safe_log.py"] and '"About 2 weeks"' in PAGE
    # The other two come from the server.
    assert not re.search(r"\b(90|365)\b", PAGE)


def test_the_page_and_the_document_name_all_that_a_login_holds():
    assert "how much of it was new, points, what we decided and why, and an analyst's verdict" in PAGE
    assert "the measured features, points, reasons, decision, result and verdict" in Path("docs/privacy.md").read_text(encoding="utf-8")
    assert "what we measured to get them" in CODE["account.py"]


def test_the_defaults_are_the_same_everywhere():
    for name, usual in (("LOGIN_RETENTION_DAYS", 90), ("LOG_RETENTION_DAYS", 365), ("ACCOUNT_DELETIONS_PER_HOUR", 10)):
        assert f"{name}={usual}\n" in Path(".env.example").read_text(encoding="utf-8")
        assert f"${{{name}:-{usual}}}" in COMPOSE
        assert f'"{name}": {usual}' in Path("migrations/env.py").read_text(encoding="utf-8")
        assert f"| `{name}` | {usual} |" in Path("docs/guide.md").read_text(encoding="utf-8")


def test_the_documents_name_the_same_limits_and_no_address():
    privacy, security = (Path(name).read_text(encoding="utf-8") for name in ("docs/privacy.md", "SECURITY.md"))
    assert {"90 days", "365 days", "30 minutes", "5 minutes", "1 minute", "1 hour"} <= set(
        re.findall(r"\d+ (?:days|minutes|minute|hour)", privacy))
    assert "At most 10 accounts can be deleted in an hour" in privacy and "up to 10 accounts an hour" in security
    assert set(re.findall(r"`(__Host-\w+)`", privacy)) == set(re.findall(r'\["(__Host-\w+)"', PAGE))
    assert not re.search(r"[\w.]+@[\w.]+", privacy + security)


def test_nobody_claims_compliance():
    texts = [PAGE, *(path.read_text(encoding="utf-8") for path in (*Path().glob("*.md"), *Path("docs").rglob("*.md")))]
    assert not re.search(r"GDPR[- ]compliant|complies with the GDPR|fully compliant", "".join(texts), re.I)
    assert "GDPR principles in mind" in re.sub(r"\s+", " ", PAGE)
