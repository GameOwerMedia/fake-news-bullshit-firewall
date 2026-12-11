import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"   # json fixtures of the shared modules (guru, trend); tests/fixtures.py is a different, older module
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def sample() -> dict:
    return copy.deepcopy(json.loads((ROOT / "examples" / "sample-report.json").read_text(encoding="utf-8")))


def claim(rep: dict, cid: str) -> dict:
    return next(c for c in rep["claims"] if c["id"] == cid)


def load(name: str):
    """A json fixture of the shared modules from tests/fixtures (the copied module tests read their stored inputs with this)."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fresh(name: str):
    return copy.deepcopy(load(name))
