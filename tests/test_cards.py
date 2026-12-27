"""Every number in the README, the model card and the data card comes from a saved file."""

import json
import re
from pathlib import Path

import pytest

README = Path("README.md").read_text(encoding="utf-8")
METHODS = {"Rules (live)": "rules", "Freeman": "freeman", "Isolation Forest": "forest", "XGBoost": "xgboost"}
RESULTS = json.loads(Path("reports/week3_results.json").read_text(encoding="utf-8"))
TEST = RESULTS["test_period"]["methods"]
SOURCES = [*Path("reports").glob("week*.md"), *Path("configs").glob("*.json"), *Path("models/live").glob("*.json"),
           Path("docs/decision-rule.md"), Path("docs/evaluation-plan.md"), Path(".env.example"), Path("reports/login_counts.json")]


def row(*cells):
    return "| " + " | ".join(cells) + " |"


def table(first, lines):
    return "\n".join([row(first, *METHODS), "|" + "---|" * (len(METHODS) + 1),
                      *(row(name, *(show(TEST[m]) for m in METHODS.values())) for name, show in lines)])


def caught(group):
    def show(result):
        r = result["real_takeovers"][group]
        low, high = (f"{100 * x:.0f}" for x in r["interval"])
        return f"{r['caught']} of {r['of']} ({low} to {high}%)"
    return show


def percent(*path):
    def show(result):
        for key in path:
            result = result[key]
        return f"{100 * result:.1f}%"
    return show


def tables():
    return {
        "labelled": table("Caught", [("With login history", caught("with_history")), ("All", caught("all"))]),
        "simulated": table("Caught", [
            *((f"Type {kind}", percent("detection", kind, "rate")) for kind in "ABCD"),
            ("Average of A to C", percent("average_abc", "rate")),
            ("By chance", percent("random_would_catch")),
            ("Successful logins that needed a code", percent("validation", "overall")),
        ]),
    }


def test_the_model_card_shows_the_saved_results():
    card = Path("MODEL_CARD.md").read_text(encoding="utf-8")
    for name, text in tables().items():
        assert text in card, name
        assert text in README, name
    pooled = RESULTS["walk_forward"]["pooled"]
    a, b, c, d = (pooled[method] for method in METHODS.values())
    assert (f"rules caught {a['with_history']['caught']} of {a['with_history']['of']} with login history "
            f"({a['all']['caught']} of {a['all']['of']} in total), Freeman {b['all']['caught']}, "
            f"Isolation Forest {c['all']['caught']} and XGBoost {d['all']['caught']}.") in card


def test_the_readme_shows_the_final_test_and_the_live_rules():
    rules, model, same = TEST["rules"], TEST["xgboost"], TEST["xgboost: comparison only"]
    average, codes = percent("average_abc", "rate"), (f"{100 * m['validation']['overall']:.2f}%" for m in (rules, model))
    found = {name: [f"{m['real_takeovers'][name]['caught']} of {m['real_takeovers'][name]['of']}" for m in (rules, model)]
             for name in ("all", "with_history")}
    for line in (f"average of types A to C | {average(rules)} | **{average(model)}** |",
                 f"at the same number of codes | {average(rules)} | **{average(same)}** |",
                 "**Labelled takeovers** caught | **{}** | {} |".format(*found["all"]),
                 "with login history | **{}** | {} |".format(*found["with_history"]),
                 "were asked for a code | {} | {} |".format(*codes)):
        assert line in README, line
    points = [r["weight"] for r in json.loads(Path("models/live/rules.json").read_text(encoding="utf-8"))["rules"]]
    table = README.split("| Rule | Points |")[1].split("| **Total**")[0]
    assert [int(n) for n in re.findall(r"^\| [^|]+ \| (\d+) \|", table, re.M)] == points
    assert f"<b>{len(points)}</b><br>rules live" in README and f"<b>{len(METHODS)}</b><br>detection methods" in README


def test_the_readme_counts_the_logins_and_the_tests():
    counts = json.loads(Path("reports/login_counts.json").read_text(encoding="utf-8"))
    logins = counts["logins"]
    assert counts["split_sha256"] == json.loads(Path("configs/split.json").read_text(encoding="utf-8"))["sha256"]
    assert logins["all"] == logins["train"] + logins["validation"] + logins["test"]
    assert f"<b>{logins['all'] / 1e6:.1f}M</b>" in README
    assert f"used {logins['test'] / 1e6:.1f}M of the {logins['all'] / 1e6:.1f}M records" in README
    for name, number in json.loads(Path("reports/test_counts.json").read_text(encoding="utf-8"))["tests"].items():
        assert f"| {name} | {number} |" in README, name


@pytest.mark.skipif(not Path("data/processed/full/split.json").exists(), reason="run python -m knownlogin.split first")
def test_the_saved_login_counts_are_those_of_the_dataset():
    periods = json.loads(Path("data/processed/full/split.json").read_text(encoding="utf-8"))["B_labelled_months"]["periods"]
    saved = json.loads(Path("reports/login_counts.json").read_text(encoding="utf-8"))["logins"]
    assert {name: period["rows"] for name, period in periods.items()} == {n: saved[n] for n in periods}


@pytest.mark.parametrize("card", ["README.md", "MODEL_CARD.md", "DATA_CARD.md"])
def test_every_other_number_is_in_a_saved_file(card):
    def numbers(text):
        text = re.sub(r"```.*?```|\]\([^)]*\)|`[^`]*`|https?://\S+", " ", text, flags=re.S)   # links and code are not results
        text = re.sub(r'(?<= )(width|height|media|srcset|src|href)="[^"]*"', " ", text)
        return {n.rstrip(".,").replace(",", "") for n in re.findall(r"\d[\d,.]*", text)}
    text = Path(card).read_text(encoding="utf-8")
    for one in tables().values():
        text = text.replace(one, "")
    text = re.sub(r"^(\d+\. |#.*|\| (Where|Licence) \|.*)", "", text, flags=re.M)
    known = set().union(*(numbers(p.read_text(encoding="utf-8").replace("`", " ")) for p in SOURCES))
    # Percentages in the text are rounded from the first table's file.
    known |= {f"{100 * x:.1f}" for m in TEST.values() for x in (
        m["validation"]["overall"], m["average_abc"]["rate"], m["detection"]["C"]["rate"])}
    if card == "README.md":   # the tests above check these, and 3.12 is the Python version
        known |= {"22.7", "4.5", "3.12"} | numbers(Path("reports/test_counts.json").read_text(encoding="utf-8"))
    assert numbers(text) - known == set()
