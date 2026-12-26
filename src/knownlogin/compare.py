"""Compare the rules with the Freeman-style baseline on simulated attacks, validation period.

    python -m knownlogin.compare

Run knownlogin.simulate first. Real takeover labels are never read. Every method is shown next
to what random challenges would catch, as fixed in docs/decision-rule.md.
"""

import json
import math
import random
from collections import Counter
from pathlib import Path

import duckdb

from knownlogin import freeman, rules
from knownlogin.audit import PROCESSED, connect, fetch_dict, fetch_dicts
from knownlogin.split import load_split

LABEL = "simulated attacks, validation period"
RULES_THRESHOLD = 45    # fixed in week 1
FREEMAN_VERSIONS = ("freeman", "freeman_paper")
AVERAGED = "ABC"        # D is a control, see docs/decision-rule.md
RESAMPLES = 2_000
SEED = 2022
Z95 = 1.959964


def wilson(caught: int, of: int) -> tuple[float, float]:
    """95% interval for a share."""
    share, square = caught / of, Z95 ** 2 / of
    middle = share + square / 2
    spread = Z95 * math.sqrt(share * (1 - share) / of + square / (4 * of))
    return max(0.0, (middle - spread) / (1 + square)), min(1.0, (middle + spread) / (1 + square))


def bootstrap(values: dict[str, list[float]], reference: str) -> tuple[dict, dict]:
    """95% intervals for each mean and for its difference from the reference.

    Victims are drawn again with replacement. One draw is used for all methods at once, so each
    victim's results stay together.
    """
    names = list(values)
    patterns = Counter(zip(*values.values(), strict=True))
    kinds = sorted(patterns)
    weights = [patterns[k] for k in kinds]
    victims = sum(weights)
    rng = random.Random(SEED)
    means = {name: [] for name in names}
    for _ in range(RESAMPLES):
        drawn = Counter(rng.choices(range(len(kinds)), weights=weights, k=victims))
        for i, name in enumerate(names):
            means[name].append(math.fsum(kinds[k][i] * n for k, n in drawn.items()) / victims)

    def middle_95(draws: list[float]) -> tuple[float, float]:
        ordered = sorted(draws)
        return ordered[int(0.025 * RESAMPLES)], ordered[int(0.975 * RESAMPLES) - 1]

    differences = {name: [a - b for a, b in zip(means[name], means[reference], strict=True)]
                   for name in names}
    return ({n: middle_95(d) for n, d in means.items()},
            {n: middle_95(d) for n, d in differences.items()})


def pick_cutoff(con: duckdb.DuckDBPyConnection, method: str, period: str, budget: int) -> float:
    """The lowest score that challenges at most `budget` logins of the period."""
    (cutoff,) = con.execute(f"""
        SELECT min(score) FROM (
            SELECT {method} AS score, sum(count(*)) OVER (ORDER BY {method} DESC) AS challenged
            FROM logins WHERE period = ? AND {method} IS NOT NULL GROUP BY {method})
        WHERE challenged <= ?""", [period, budget]).fetchone()
    return math.inf if cutoff is None else cutoff


def challenge_rate(con: duckdb.DuckDBPyConnection, method: str, cutoff: float,
                   period: str) -> dict:
    challenged, logins, returning = con.execute(f"""
        SELECT count(*) FILTER ({method} >= ?), count(*), count(*) FILTER (no_history = 0)
        FROM logins WHERE period = ?""", [cutoff, period]).fetchone()
    # First-ever logins are never challenged, so every challenge falls on a returning user.
    return {"challenged": challenged, "overall": challenged / logins,
            "returning": challenged / returning}


def next_lower(con: duckdb.DuckDBPyConnection, method: str, cutoff: float, period: str) -> dict:
    """The rate one step below the cutoff. Many tied logins make this a big step."""
    (lower,) = con.execute(f"SELECT max({method}) FROM logins WHERE period = ? AND {method} < ?",
                           [period, cutoff]).fetchone()
    return {"cutoff": lower, **challenge_rate(con, method, lower, period)}


def score_everything(con: duckdb.DuckDBPyConnection, folder: Path, cutoffs: dict,
                     fit_cutoffs: dict | None = None) -> None:
    """Create logins (real, successful, before cutoffs["test_start"]) and attacks, scored by all.

    Freeman's worldwide counts come from the train period of fit_cutoffs.
    """
    events, sim = folder / "events.parquet", folder / "sim"
    fitted = freeman.fit(con, events, fit_cutoffs or cutoffs)
    freeman.score(con, events, cutoffs, fitted, "freeman_logins")
    rules.score(con, folder / "features", events)
    con.execute("""CREATE OR REPLACE TEMP TABLE logins AS
                   SELECT row_id, period, no_history, score AS rules, freeman, freeman_paper
                   FROM scored JOIN freeman_logins USING (row_id)""")
    freeman.score(con, sim / "events.parquet", cutoffs, fitted, "freeman_attacks")
    rules.score(con, sim / "features", sim / "events.parquet")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE attacks AS
        SELECT a.attack_id, a.kind, a.period, a.victim_row_id, a.abroad, a.complete, f.prior_successes,
               s.score AS rules, m.freeman, m.freeman_paper
        FROM '{sim.as_posix()}/attacks.parquet' a
        JOIN '{sim.as_posix()}/features/*.parquet' f ON f.row_id = a.attack_id
        JOIN scored s ON s.row_id = a.attack_id
        JOIN freeman_attacks m ON m.row_id = a.attack_id""")


def choose_settings(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[str, float]]:
    """Name each way of setting a cutoff: {name: (method, cutoff)}."""
    same_rate = challenge_rate(con, "rules", RULES_THRESHOLD, "train")["challenged"]
    on_validation = challenge_rate(con, "rules", RULES_THRESHOLD, "validation")["challenged"]
    (train_logins,) = con.execute("SELECT count(*) FROM logins WHERE period = 'train'").fetchone()
    limit = int(rules.MAX_CHALLENGE_RATE * train_logins)
    settings = {"rules": ("rules", RULES_THRESHOLD)}
    for method in FREEMAN_VERSIONS:
        settings |= {
            f"{method}: train cutoff, same rate":
                (method, pick_cutoff(con, method, "train", same_rate)),
            f"{method}: train cutoff, up to 5%": (method, pick_cutoff(con, method, "train", limit)),
            # A live system cannot do this: it needs the logins it is about to judge.
            f"{method}: comparison only":
                (method, pick_cutoff(con, method, "validation", on_validation)),
        }
    return settings


def detection(con: duckdb.DuckDBPyConnection, method: str, cutoff: float, random_catch: float,
              group: str) -> dict:
    """Caught, of, rate and interval for each group of simulated validation attacks."""
    rows = con.execute(f"""
        SELECT {group} AS name, count(*) FILTER ({method} >= $cutoff), count(*) FROM attacks
        WHERE period = 'validation' AND complete AND name IS NOT NULL
        GROUP BY name ORDER BY name""", {"cutoff": cutoff}).fetchall()
    result = {}
    for name, caught, of in rows:
        interval = wilson(caught, of)
        result[name] = {"caught": caught, "of": of, "rate": caught / of, "interval": interval,
                        "has_skill": interval[0] > random_catch}
    return result


def measure(con: duckdb.DuckDBPyConnection, chosen: dict[str, tuple[str, float]],
            reference: str = "rules") -> tuple[dict, int]:
    """Challenge rates and detection for each {name: (method, cutoff)}, and the victim count.

    Methods are columns of logins and attacks. The judged period is called validation there.
    """
    settings, per_victim = {}, {}
    for name, (method, cutoff) in chosen.items():
        rates = {p: challenge_rate(con, method, cutoff, p) for p in ("train", "validation")}
        random_catch = rates["validation"]["returning"]
        by_kind = detection(con, method, cutoff, random_catch, "kind")
        unchanged = by_kind.pop("original")
        settings[name] = {
            "cutoff": cutoff, **rates,
            "next_lower": {p: next_lower(con, method, cutoff, p) for p in rates},
            "random_would_catch": random_catch, "detection": by_kind,
            "same_victims_unchanged": unchanged,
            "a_by_country": detection(con, method, cutoff, random_catch,
                                      "CASE WHEN kind = 'A' THEN if(abroad, 'abroad', 'home') END"),
            "abc_by_earlier_logins": detection(con, method, cutoff, random_catch, """
                CASE WHEN kind NOT IN ('A', 'B', 'C') THEN NULL WHEN prior_successes < 3 THEN '1-2'
                     WHEN prior_successes < 10 THEN '3-9' ELSE 'at least 10' END"""),
        }
        per_victim[name] = [row[0] for row in con.execute(f"""
            SELECT avg(({method} >= $cutoff)::INTEGER) FROM attacks
            WHERE period = 'validation' AND complete AND list_contains($kinds, kind)
            GROUP BY victim_row_id ORDER BY victim_row_id""",
            {"cutoff": cutoff, "kinds": list(AVERAGED)}).fetchall()]

    means, differences = bootstrap(per_victim, reference=reference)
    victims = len(per_victim[reference])
    average = {name: math.fsum(values) / victims for name, values in per_victim.items()}
    for name, setting in settings.items():
        setting["average_abc"] = {"rate": average[name], "interval": means[name]}
        setting["difference_from_rules_abc"] = {"rate": average[name] - average[reference],
                                                "interval": differences[name]}
    return settings, victims


def unchanged_victims_differ(con: duckdb.DuckDBPyConnection) -> int:
    """The fingerprint check again, now for Freeman: an unchanged victim scores as in real life."""
    return fetch_dict(con, """
        SELECT count(*) FILTER (a.freeman IS DISTINCT FROM l.freeman
                                OR a.freeman_paper IS DISTINCT FROM l.freeman_paper
                                OR a.rules IS DISTINCT FROM l.rules) AS n
        FROM attacks a LEFT JOIN logins l ON l.row_id = a.victim_row_id
        WHERE a.kind = 'original'""")["n"]


def evaluate(con: duckdb.DuckDBPyConnection, folder: Path, cutoffs: dict) -> dict:
    score_everything(con, folder, cutoffs)
    settings, victims = measure(con, choose_settings(con))
    dropped = fetch_dict(con, """SELECT count(*) AS n FROM attacks WHERE period = 'validation'
                                 AND kind = 'original' AND NOT complete""")["n"]
    reasons = {kind: fetch_dicts(con, f"""
        SELECT rules AS score, count(*) AS attacks FROM attacks
        WHERE period = 'validation' AND complete AND kind = '{kind}'
        GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 5""") for kind in "ABCD"}
    return {"label": LABEL, "seed": SEED, "split_sha256": cutoffs["sha256"],
            "complete_victims": victims, "dropped_victims": dropped,
            "unchanged_victims_with_a_different_score": unchanged_victims_differ(con), "settings": settings,
            "most_common_rule_scores": reasons}


def main() -> None:
    folder = PROCESSED / "full"
    with connect() as con:
        result = evaluate(con, folder, load_split())
    if result["unchanged_victims_with_a_different_score"]:
        raise SystemExit("STOP: unchanged victims do not get the scores of their real logins.")
    (folder / "compare.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{LABEL}, {result['complete_victims']} victims")
    for name, s in result["settings"].items():
        caught = " ".join(f"{k}={d['rate']:.1%}" for k, d in s["detection"].items())
        print(f"{name:40} validation {s['validation']['overall']:.2%} "
              f"returning/random {s['random_would_catch']:.2%} | {caught} "
              f"| ABC {s['average_abc']['rate']:.1%}")


if __name__ == "__main__":
    main()
