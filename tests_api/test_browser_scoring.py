"""The browser demo scores in TypeScript, so both sides are held to the same cases.

This test says what the real scoring gives. web/tests/parity.spec.ts checks the browser version against the
same file. After a change of the rules, write the file again:
docker compose --profile test run --rm --build -e WRITE_CASES=1 -v ./web/tests:/app/web/tests tests pytest tests_api/test_browser_scoring.py
"""

import json
import os
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from test_scoring import LIVE, add_failure, add_trusted, add_users

from knownlogin_api.scoring import Login, score

FILE = Path("web/tests/scoring-cases.json")
AT = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
HOUR, DAY, TINY = timedelta(hours=1), timedelta(days=1), timedelta(milliseconds=1)   # browsers count in milliseconds
USUAL = ("192.0.2.1", "NO", 100, "desktop", "Windows", "Chrome")
VALUES = (("192.0.2.1", "192.0.2.2", "192.0.2.3"), ("NO", "SE", "BR"), (100, 200, 300),
          ("desktop", "mobile"), ("Windows", "iOS", "Android"), ("Chrome", "Firefox", "Safari"))


def edges():
    """The limits of each rule. Every case is a login at AT and what came before: how long ago, and what was seen."""
    for gap, count in ((HOUR, 3), (HOUR + TINY, 3), (HOUR, 2), (24 * HOUR, 10), (24 * HOUR + TINY, 10), (24 * HOUR, 9)):
        yield USUAL, [(9 * DAY, USUAL)], [gap] * count + [timedelta(0)] * 10   # the same moment is not earlier
    for other, same in ((19, 1), (20, 1), (10, 0), (9, 0)):   # a share of 5%, less, and too few logins
        yield USUAL, [((n + 2) * DAY + 8 * HOUR, USUAL) for n in range(other)] + [(40 * DAY, USUAL)] * same, []
    unknown = (None,) * 6
    yield USUAL, [], []
    yield USUAL, [(DAY, unknown)], []
    yield unknown, [(DAY, USUAL)], []
    yield USUAL, [(timedelta(0), USUAL)], []


def cases():
    yield from edges()
    chance = random.Random(7)
    def seen():
        return tuple(None if chance.random() < 0.1 else chance.choice(values[:chance.randint(1, 3)]) for values in VALUES)
    for _ in range(60):
        yield (seen(), [(TINY * chance.randrange(1, 20 * 86_400_000), seen()) for _ in range(chance.randrange(16))],
               [TINY * chance.randrange(1, 6 * 3_600_000) for _ in range(chance.choice((0, 0, 2, 5, 12)))])


def test_the_browser_demo_is_checked_against_the_real_scoring(db):
    everything = list(cases())
    found, fired = [], set()
    for user, (login, trusted, failed) in zip(add_users(db, len(everything)), everything, strict=True):
        for ago, was in trusted:
            add_trusted(db, user, AT - ago, Login(*was))
        for ago in failed:
            add_failure(db, user, AT - ago)
        got = score(db, LIVE, user, Login(*login), AT)
        fired.update(got.reasons)
        found.append({"login": login, "trusted": [[ago // TINY, *was] for ago, was in trusted],
                      "failed": [ago // TINY for ago in failed],
                      "features": got.features, "score": got.score, "reasons": got.reasons})
    assert fired == {rule.code for rule in LIVE.rules}
    saved = {"at": AT.isoformat(), "cases": json.loads(json.dumps(found))}
    if os.environ.get("WRITE_CASES"):
        rows = ",\n".join(json.dumps(case, separators=(",", ":")) for case in found)
        FILE.write_text(f'{{"at": "{AT.isoformat()}", "cases": [\n{rows}\n]}}\n', encoding="utf-8")
    assert json.loads(FILE.read_text(encoding="utf-8")) == saved
