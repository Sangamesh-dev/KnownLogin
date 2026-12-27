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


def test_the_study_page_shows_the_final_results():
    page = Path("web/src/pages/ChosenRules.tsx").read_text(encoding="utf-8")
    methods = json.loads(Path("reports/week3_results.json").read_text(encoding="utf-8"))["test_period"]["methods"]
    share = {name: f"{100 * one['average_abc']['rate']:.1f}" for name, one in methods.items()}
    real = {name: one["real_takeovers"] for name, one in methods.items()}
    assert f"SIMULATED = {{ rules: {share['rules']}, xgboost: {share['xgboost']} }}" in page
    assert (f"TAKEOVERS = {{ all: {real['rules']['all']['of']}, withHistory: {real['rules']['with_history']['of']}, "
            f"rules: {real['rules']['all']['caught']}, xgboost: {real['xgboost']['all']['caught']} }}") in page
    # First logins are never challenged, so the same number is caught with and without them.
    assert all(one["all"]["caught"] == one["with_history"]["caught"] for one in real.values())
    text = " ".join(page.split())
    same = "xgboost: comparison only"
    assert f"XGBoost then caught {share[same]}% of the simulated attacks against {share['rules']}%, " \
           f"and still {real[same]['all']['caught']} of the 16 takeovers" in text
    assert f"Isolation Forest caught {real['forest']['all']['caught']} of the 16, but it asked for a code on " \
           f"{100 * methods['forest']['validation']['overall']:.2f}% of all logins" in text


def test_the_rules_caught_share_of_copied_devices():
    page = Path("web/src/pages/FollowLogin.tsx").read_text(encoding="utf-8")
    methods = json.loads(Path("reports/week3_results.json").read_text(encoding="utf-8"))["test_period"]["methods"]
    assert f"caught only {100 * methods['rules']['detection']['C']['rate']:.1f}%" in page
