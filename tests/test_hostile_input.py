"""Hostile or malformed input ends in a clear error or an honest NO_TEXT, never a traceback (audit S5, W4).

The deep fixtures are built in the test, so the repository carries no large files.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fixtures as X
import fnbf
import fnbf_check as C
import fnbf_extract as E
from helpers import ROOT, SCRIPTS

FNBF = str(SCRIPTS / "fnbf.py")
URL = "https://news.example.com/a"


def cli(*args, home=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("FNBF_DEBUG", None)
    if home:
        env["FNBF_HOME"] = home
    return subprocess.run([sys.executable, "-I", FNBF, *args], capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)


def inproc(*args):
    """fnbf.main in this process: (exit code, stderr). A raw exception propagates, so a traceback fails the test."""
    err, out = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
        try:
            code = fnbf.main(list(args))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, err.getvalue()


class DeepMarkupTests(unittest.TestCase):
    def test_a_500_kb_page_of_100000_nested_divs_is_read_not_crashed(self):
        html = "<html><body>" + "<div>" * 100_000 + "<p>The council approved 4.2 million for the bridge in 2026, said the budget office.</p>" + "</div>" * 100_000 + "</body></html>"
        self.assertGreater(len(html), 500_000)
        t0 = time.time()
        page = E.extract(html)               # the audit's reproduction raised RecursionError here
        self.assertLess(time.time() - t0, 60)
        self.assertIsInstance(page["text"], str)

    def test_deep_nesting_is_cut_not_lost(self):
        html = "<html><body><article>" + "<span>" * 5000 + "<p>The council approved 4.2 million for the new bridge, according to the budget office.</p>" + "</span>" * 5000 + "</article></body></html>"  # 5x the recursion limit
        page = E.extract(html)
        self.assertIn("4.2 million", page["text"])

    def test_unclosed_tags_and_stray_end_tags(self):
        page = E.extract("<div>" * 3000 + "</i></b>" * 3000 + "<p>The council approved 4.2 million for the new bridge, according to the budget office.</p>")
        self.assertIsInstance(page["text"], str)

    def test_deeply_nested_jsonld_is_ignored(self):
        ld = "[" * 50_000 + "]" * 50_000
        html = ('<html><head><script type="application/ld+json">' + ld + "</script></head><body><article><p>"
                "The council approved 4.2 million for the new bridge, according to the budget office, in 2026.</p></article></body></html>")
        self.assertIn("4.2 million", E.extract(html)["text"])
        ld = '{"a":' * 50_000 + "1" + "}" * 50_000
        self.assertIsInstance(E.extract('<script type="application/ld+json">' + ld + "</script><p>x</p>")["text"], str)

    def test_run_check_on_a_deep_page_writes_a_report(self):
        html = "<html><body>" + "<div>" * 20_000 + "<p>The council approved 4.2 million for the bridge in 2026, said the budget office.</p>" + "</div>" * 20_000 + "</body></html>"
        with tempfile.TemporaryDirectory() as td:
            out = C.run_check(url=URL, home=Path(td), http_get=X.FakeNet(default=X.resp(body=html)))
            self.assertIn(out["status"], ("OK", "NO_TEXT"))
            self.assertTrue((out["folder"] / "report.md").is_file())


class CliInputTests(unittest.TestCase):
    def test_missing_file_is_a_clear_error(self):
        for args in (("check", "--file", "does-not-exist.txt"), ("claims", "--file", "does-not-exist.txt"), ("validate", "does-not-exist.json"),
                     ("level", "does-not-exist.json"), ("render", "does-not-exist.json")):
            code, err = inproc(*args)
            self.assertEqual(code, 2, (args, err))
            self.assertIn("error: cannot read", err, args)
        r = cli("check", "--file", "does-not-exist.txt")      # and through the real command line
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_wrong_json_shapes_are_clear_errors(self):
        with tempfile.TemporaryDirectory() as td:
            for name, body in (("list.json", "[1, 2]"), ("string.json", '"x"'), ("broken.json", "{"), ("empty.json", ""),
                               ("deep.json", "[" * 50_000 + "]" * 50_000)):
                p = Path(td) / name
                p.write_text(body, encoding="utf-8")
                for cmd in ("validate", "level", "render"):
                    code, err = inproc(cmd, str(p))
                    self.assertEqual(code, 2, (name, cmd, err))
                    self.assertIn("error:", err)

    def test_malformed_report_shapes_do_not_traceback(self):
        sample = json.loads((ROOT / "examples" / "sample-report.json").read_text(encoding="utf-8"))
        shapes = [{"claims": "x"}, {"claims": [1, 2]}, {"claims": [None]}, {"subject": 5}, {"limitations": 5}]
        deep = dict(sample, claims=[dict(sample["claims"][0], checks=[1])])
        with tempfile.TemporaryDirectory() as td:
            for i, shape in enumerate(shapes + [deep]):
                p = Path(td) / f"s{i}.json"
                p.write_text(json.dumps(shape), encoding="utf-8")
                for cmd in (("validate", str(p)), ("level", str(p)), ("render", str(p)), ("render", str(p), "--force")):
                    code, _err = inproc(*cmd)            # a raw exception would fail the test here
                    self.assertIn(code, (0, 1, 2), (shape, cmd))

    def test_the_traceback_is_available_on_request(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text(json.dumps({"claims": "x"}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"FNBF_DEBUG": "1"}):
                with self.assertRaises(AttributeError):
                    inproc("render", str(p), "--force")


if __name__ == "__main__":
    unittest.main()
