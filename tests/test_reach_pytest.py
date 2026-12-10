"""Runs the pytest suite of the account check and the readers (tests/reach) inside the unittest suite.

Those tests use pytest features (parametrize, fixtures, an autouse conftest), so unittest cannot collect them directly. This
wrapper runs pytest in a child process and checks its own summary line, so `python -m unittest discover -s tests` really
covers them and a silently deselected or skipped-everything run fails. pytest is a development dependency (`pip install
pytest`, extra `dev`). Set FNBF_SKIP_REACH_PYTEST=1 to skip this wrapper on a machine without it; CI never sets it.
"""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

REACH = Path(__file__).resolve().parent / "reach"
MIN_PASSED = 680           # 686 at the time of writing; a drop below this means tests were deselected or lost


class ReachSuiteRunsUnderPytest(unittest.TestCase):
    @unittest.skipIf(os.environ.get("FNBF_SKIP_REACH_PYTEST") == "1", "FNBF_SKIP_REACH_PYTEST=1")
    def test_reach_suite(self):
        if "PYTEST_CURRENT_TEST" in os.environ:       # set only while pytest runs a test, so it has to be read here
            self.skipTest("already running under pytest: tests/reach is collected directly")
        try:
            import pytest  # noqa: F401
        except ImportError:
            self.fail("pytest is not installed: pip install pytest (or set FNBF_SKIP_REACH_PYTEST=1 to skip this suite)")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(REACH)],
                           capture_output=True, text=True, timeout=600, env=env, cwd=str(REACH.parent.parent))
        tail = (p.stdout or "")[-1500:] + (p.stderr or "")[-500:]
        self.assertEqual(p.returncode, 0, tail)
        m = re.search(r"(\d+) passed", p.stdout)
        self.assertIsNotNone(m, tail)
        self.assertGreaterEqual(int(m.group(1)), MIN_PASSED, tail)
        self.assertNotRegex(p.stdout, r"\d+ (failed|error)", tail)


if __name__ == "__main__":
    unittest.main()
