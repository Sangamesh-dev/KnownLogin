"""The points on the "How it works" page are those of the live rules."""

import json
import re
from pathlib import Path


def test_the_page_shows_the_live_points_and_limit():
    page = Path("web/src/flow.ts").read_text(encoding="utf-8")
    live = json.loads(Path("models/live/live.json").read_text(encoding="utf-8"))
    rules = json.loads(Path("models/live/rules.json").read_text(encoding="utf-8"))["rules"]
    assert re.findall(r'\["([A-Z_]+)", (\d+)\]', page) == [(r["code"], str(r["weight"])) for r in rules]
    assert f"LIMIT = {live['threshold']};" in page
