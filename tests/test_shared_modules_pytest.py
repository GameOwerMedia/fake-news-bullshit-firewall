"""Runs the copied tests of the shared modules (guru, trend, deepfake) inside the unittest suite.

Those tests are pytest style (plain functions, tmp_path, parametrize), so unittest cannot collect them directly. This wrapper runs pytest on them in a child
process and checks its summary line, so `python -m unittest discover -s tests` covers them too and a run that silently selected nothing fails.
pytest is a development dependency; set FNBF_SKIP_REACH_PYTEST=1 to skip this wrapper (the same switch as for tests/reach); CI never sets it.
"""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
FILES = sorted(p.name for p in TESTS.glob("test_guru*.py")) + ["test_trend.py", "test_deepfake.py"]
MIN_PASSED = 60          # 63 at the time of writing (and 1 skipped: the live GBF comparison, which needs GBF_SCRIPTS_DIR)


class SharedModuleTestsRunUnderPytest(unittest.TestCase):
    @unittest.skipIf(os.environ.get("FNBF_SKIP_REACH_PYTEST") == "1", "FNBF_SKIP_REACH_PYTEST=1")
    def test_shared_module_suite(self):
        if "PYTEST_CURRENT_TEST" in os.environ:
            self.skipTest("already running under pytest: the copied tests are collected directly")
        try:
            import pytest  # noqa: F401
        except ImportError:
            self.fail("pytest is not installed: pip install pytest (or set FNBF_SKIP_REACH_PYTEST=1 to skip this suite)")
        self.assertGreaterEqual(len(FILES), 11)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *[str(TESTS / f) for f in FILES]],
                           capture_output=True, text=True, timeout=600, env=env, cwd=str(TESTS.parent))
        tail = (p.stdout or "")[-1500:] + (p.stderr or "")[-500:]
        self.assertEqual(p.returncode, 0, tail)
        m = re.search(r"(\d+) passed", p.stdout)
        self.assertIsNotNone(m, tail)
        self.assertGreaterEqual(int(m.group(1)), MIN_PASSED, tail)
        self.assertNotRegex(p.stdout, r"\d+ (failed|error)", tail)


if __name__ == "__main__":
    unittest.main()
