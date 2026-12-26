"""Load the saved rules, and refuse to start if they are not exactly the ones we tested."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

LIVE_FOLDER = Path("models/live")
# live.json holds the threshold and the hash of rules.json, so pinning it here protects both.
LIVE_SHA256 = "024e2d02b3e51e78ef43783b8948d5ab3738c84b8cacf984ef06f1d5fe72333e"


class RulesError(RuntimeError):
    """The saved rules are missing or changed. The API must not start."""


@dataclass(frozen=True)
class Rule:
    code: str
    weight: int
    condition: str
    text: str


@dataclass(frozen=True)
class LiveRules:
    version: str
    threshold: int
    rules: tuple[Rule, ...]


def read(path: Path, sha256: str) -> dict:
    try:
        content = path.read_bytes()
    except OSError as error:
        raise RulesError(f"cannot read {path}") from error
    if hashlib.sha256(content).hexdigest() != sha256:
        raise RulesError(f"{path} is not the file that was tested")
    return json.loads(content)


def load(folder: Path = LIVE_FOLDER) -> LiveRules:
    live = read(folder / "live.json", LIVE_SHA256)
    saved = read(folder / live["file"], live["sha256"])
    return LiveRules(live["version"], live["threshold"], tuple(Rule(**r) for r in saved["rules"]))
