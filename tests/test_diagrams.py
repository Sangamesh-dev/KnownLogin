"""The pictures of the README are up to date, use the live points, and are safe to open."""

import base64
import json
import re
import sys
from pathlib import Path

sys.path.append("scripts")
import make_diagrams  # noqa: E402


def test_the_saved_pictures_are_the_drawn_ones():
    for name, picture in make_diagrams.pictures().items():
        assert (make_diagrams.FOLDER / name).read_text(encoding="utf-8") == picture, f"run scripts/make_diagrams.py: {name}"


def test_the_animation_uses_the_live_points():
    rules = {r["code"]: r["weight"] for r in json.loads(Path("models/live/rules.json").read_text(encoding="utf-8"))["rules"]}
    assert [points for _, points in make_diagrams.RULES] == [rules[code] for code in ("NEW_COUNTRY", "NEW_NETWORK", "NEW_IP")]


EMBEDDED = re.compile(r'href="data:image/svg\+xml;base64,([^"]+)"')


def check_safe(text: str, name: str) -> None:
    """The tab icon holds our two logo files as embedded pictures, so those are checked as well."""
    for inner in EMBEDDED.findall(text):
        check_safe(base64.b64decode(inner).decode("utf-8"), f"{name}, embedded")
    text = EMBEDDED.sub("", text)
    assert not re.search(r"<(script|foreignObject|iframe|use)\b|\son\w+=|javascript:|@import|@font-face", text, re.I), name
    assert not re.search(r"(href|src)=[\"'](?!#)|url\((?!#)", text), name


def test_pictures_and_logos_load_nothing_and_run_nothing():
    files = [*Path("docs/diagrams").glob("*.svg"), *Path("docs/brand").rglob("*.svg")]
    assert len(files) >= 13
    for file in files:
        assert file.stat().st_size < 3_000_000
        check_safe(file.read_text(encoding="utf-8"), str(file))


def test_the_animation_stands_still_for_reduced_motion():
    for name in ("light", "dark", "phone-light", "phone-dark"):
        text = (make_diagrams.FOLDER / f"new-country-{name}.svg").read_text(encoding="utf-8")
        assert "@media (prefers-reduced-motion:reduce){.a{animation:none}}" in text
