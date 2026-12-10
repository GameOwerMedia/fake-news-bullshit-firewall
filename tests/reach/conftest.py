import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))          # reach_helpers
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "fake-news-bullshit-firewall" / "scripts"))   # the modules under test

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_handles_process_state():
    import fnbf_handles
    fnbf_handles._reset_process_state_for_tests()
    yield
    fnbf_handles._reset_process_state_for_tests()
