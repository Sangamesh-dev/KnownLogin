"""Every number in the model card and the data card comes from a saved file."""

import json
import re
from pathlib import Path

import pytest

METHODS = {"Rules (live)": "rules", "Freeman": "freeman", "Isolation Forest": "forest", "XGBoost": "xgboost"}
RESULTS = json.loads(Path("reports/week3_results.json").read_text(encoding="utf-8"))
TEST = RESULTS["test_period"]["methods"]
SOURCES = [*Path("reports").glob("week*.md"), *Path("configs").glob("*.json"), *Path("models/live").glob("*.json"),
           Path("docs/decision-rule.md"), Path("docs/evaluation-plan.md"), Path(".env.example")]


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
    pooled = RESULTS["walk_forward"]["pooled"]
    a, b, c, d = (pooled[method] for method in METHODS.values())
    assert (f"rules caught {a['with_history']['caught']} of {a['with_history']['of']} with login history "
            f"({a['all']['caught']} of {a['all']['of']} in total), Freeman {b['all']['caught']}, "
            f"Isolation Forest {c['all']['caught']} and XGBoost {d['all']['caught']}.") in card


@pytest.mark.parametrize("card", ["MODEL_CARD.md", "DATA_CARD.md"])
def test_every_other_number_is_in_a_saved_file(card):
    def numbers(text):
        text = re.sub(r"\]\([^)]*\)|`[^`]*`", " ", text)   # links and code are not results
        return {n.rstrip(".,").replace(",", "") for n in re.findall(r"\d[\d,.]*", text)}
    text = Path(card).read_text(encoding="utf-8")
    for one in tables().values():
        text = text.replace(one, "")
    text = re.sub(r"^(\d+\. |#.*|\| (Where|Licence) \|.*)", "", text, flags=re.M)
    known = set().union(*(numbers(p.read_text(encoding="utf-8").replace("`", " ")) for p in SOURCES))
    # Percentages in the text are rounded from the first table's file.
    known |= {f"{100 * x:.1f}" for m in TEST.values() for x in (
        m["validation"]["overall"], m["average_abc"]["rate"], m["detection"]["C"]["rate"])}
    assert numbers(text) - known == set()
