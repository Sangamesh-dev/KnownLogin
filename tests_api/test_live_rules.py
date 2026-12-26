import hashlib
import json
import shutil

import pytest

from knownlogin.rules import RULES
from knownlogin_api import rules


@pytest.fixture
def copy(tmp_path):
    shutil.copytree(rules.LIVE_FOLDER, tmp_path / "live")
    return tmp_path / "live"


def test_the_saved_rules_load_and_equal_the_offline_ones():
    live = rules.load()
    assert (live.version, live.threshold) == ("1.0.0", 45)
    assert [(r.code, r.weight, r.condition, r.text) for r in live.rules] == RULES


def test_a_changed_rules_file_stops_startup(copy):
    path = copy / "rules.json"
    path.write_bytes(path.read_bytes().replace(b'"weight": 40', b'"weight": 10'))
    with pytest.raises(rules.RulesError, match="rules.json"):
        rules.load(copy)


def test_a_changed_threshold_stops_startup(copy):
    path = copy / "live.json"
    path.write_bytes(path.read_bytes().replace(b'"threshold": 45', b'"threshold": 99'))
    with pytest.raises(rules.RulesError, match="live.json"):
        rules.load(copy)


def test_changing_both_files_consistently_still_stops_startup(copy):
    path = copy / "rules.json"
    path.write_bytes(path.read_bytes().replace(b'"weight": 40', b'"weight": 10'))
    live = json.loads((copy / "live.json").read_text(encoding="utf-8"))
    live["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (copy / "live.json").write_text(json.dumps(live, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(rules.RulesError, match="live.json"):
        rules.load(copy)


@pytest.mark.parametrize("name", ["live.json", "rules.json"])
def test_a_missing_file_stops_startup(copy, name):
    (copy / name).unlink()
    with pytest.raises(rules.RulesError, match=name):
        rules.load(copy)
