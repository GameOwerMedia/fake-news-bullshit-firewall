"""Test setup: put the engine scripts on sys.path. Tests are offline and also run under plain unittest."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts"
for p in (str(SCRIPTS),):
    if p not in sys.path:
        sys.path.insert(0, p)
