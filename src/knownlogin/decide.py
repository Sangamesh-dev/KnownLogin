"""Apply docs/decision-rule.md. This module only compares numbers and reads no data.

A duel holds, for one challenger and its opponent at matched challenge rates:
    rates       (challenger, opponent): share of successful logins challenged
    difference  {"rate", "interval"}: A to C average, challenger minus opponent
    by_kind     {"A": (challenger, opponent), ...} for A, B, C and D
    takeovers   (challenger, opponent): real takeovers caught, out of 16
"""

# Differences come from floating-point sums, so a value exactly on a limit must still pass.
TINY = 1e-9


def points(share: float) -> str:
    return f"{100 * share:+.1f} points"


def shared_conditions(duel: dict, needed: float) -> list[dict]:
    gain, (low, high) = duel["difference"]["rate"], duel["difference"]["interval"]
    losses = {kind: ours - theirs for kind, (ours, theirs) in duel["by_kind"].items()}
    worst = min(losses, key=losses.get)
    ours, theirs = duel["takeovers"]
    return [
        {"condition": "average", "needs": f"{points(needed)} or more, interval above 0",
         "measured": f"{points(gain)} ({100 * low:.1f} to {100 * high:.1f})",
         "pass": gain >= needed - TINY and low > 0},
        {"condition": "hidden loss", "needs": "at most 2 points worse on A, B, C and D",
         "measured": f"lowest difference: {points(losses[worst])} on {worst}",
         "pass": losses[worst] >= -0.02 - TINY},
        {"condition": "real takeovers", "needs": "at least as many caught",
         "measured": f"{ours} against {theirs}", "pass": ours >= theirs},
    ]


def against_rules(duel: dict) -> list[dict]:
    ours, theirs = duel["rates"]
    return [{"condition": "challenge rate", "needs": "not above the rules' rate",
             "measured": f"{100 * (theirs - ours):.2f} points below", "pass": ours <= theirs},
            *shared_conditions(duel, needed=0.05)]


def against_freeman(duel: dict) -> list[dict]:
    return shared_conditions(duel, needed=0.02)


def qualifies(conditions: list[dict]) -> bool:
    return all(c["pass"] for c in conditions)


def decide(ml_rules: dict, ml_freeman: dict, freeman_rules: dict) -> dict:
    conditions = {"ml against rules": against_rules(ml_rules),
                  "ml against freeman": against_freeman(ml_freeman),
                  "freeman against rules": against_rules(freeman_rules)}
    ok = {name: qualifies(c) for name, c in conditions.items()}
    if ok["ml against rules"] and ok["ml against freeman"]:
        live = "ml"
    else:
        live = "freeman" if ok["freeman against rules"] else "rules"
    return {"goes_live": live, "qualifies": ok, "conditions": conditions}
