import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def sample() -> dict:
    return copy.deepcopy(json.loads((ROOT / "examples" / "sample-report.json").read_text(encoding="utf-8")))


def claim(rep: dict, cid: str) -> dict:
    return next(c for c in rep["claims"] if c["id"] == cid)
