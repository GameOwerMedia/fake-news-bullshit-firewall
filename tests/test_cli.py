import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, SCRIPTS

FNBF = str(SCRIPTS / "fnbf.py")
VERIFY = str(SCRIPTS / "fnbf_verify.py")


def run(*args, script=FNBF, home=None, stdin=None):
    env = dict(os.environ)
    if home:
        env["FNBF_HOME"] = home
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run([sys.executable, "-I", script, *args], capture_output=True, text=True, encoding="utf-8",
                          env=env, timeout=60, input=stdin)


class CliTests(unittest.TestCase):
    def test_version_and_doctor(self):
        r = run("--version")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("fnbf 0.4.0", r.stdout)
        with tempfile.TemporaryDirectory() as d:
            r = run("doctor", home=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("state folder", r.stdout)
            self.assertNotIn(d + "SECRET", r.stdout)

    def test_validate_level_render_sample(self):
        sample = str(ROOT / "examples" / "sample-report.json")
        self.assertEqual(run("validate", sample).returncode, 0)
        r = run("level", sample)
        self.assertIn("BULLSHIT LEVEL: 824 / 999", r.stdout)
        r = run("render", sample)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.replace("\r\n", "\n").strip(),
                         (ROOT / "examples" / "sample-report.md").read_text(encoding="utf-8").replace("\r\n", "\n").strip())

    def test_invalid_report_is_not_rendered(self):
        rep = json.loads((ROOT / "examples" / "sample-report.json").read_text(encoding="utf-8"))
        rep["claims"][4]["verdict"] = "FALSE"  # the opinion
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            p.write_text(json.dumps(rep), encoding="utf-8")
            self.assertEqual(run("validate", str(p)).returncode, 1)
            r = run("render", str(p))
            self.assertEqual(r.returncode, 1)
            self.assertIn("refusing to render", r.stderr)

    def test_intake_makes_a_valid_skeleton(self):
        with tempfile.TemporaryDirectory() as d:
            r = run("intake", "--file", str(ROOT / "examples" / "sample-post.txt"), "--title", "Sample", home=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            folder = Path(r.stdout.splitlines()[0])
            self.assertTrue((folder / "claims.json").exists())
            self.assertTrue((folder / "source.txt").exists())
            self.assertEqual(run("validate", str(folder / "report.json")).returncode, 0)
            self.assertTrue(str(folder).startswith(d))

    def test_check_text_writes_a_draft_report(self):
        with tempfile.TemporaryDirectory() as d:
            r = run("check", "--file", str(ROOT / "examples" / "sample-post.txt"), "--title", "Sample", "--lang", "pl", home=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("status: OK", r.stdout)
            self.assertIn("BULLSHIT LEVEL: n/d", r.stdout)
            folder = Path(next(l for l in r.stdout.splitlines() if l.startswith("report: "))[8:]).parent
            self.assertTrue(str(folder).startswith(d))
            self.assertEqual(run("validate", str(folder / "report.json")).returncode, 0)
            self.assertEqual(run("validate", "--final", str(folder / "report.json")).returncode, 1)
            self.assertIn("Raport FNBF", (folder / "report.md").read_text(encoding="utf-8"))

    def test_check_refuses_what_is_not_a_public_page(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("file:///etc/passwd", "http://localhost/x", "http://127.0.0.1:8080/", "https://user:pw@example/x"):
                r = run("check", bad, home=d)
                self.assertEqual(r.returncode, 2, bad)
                self.assertIn("REFUSED", r.stdout)
            self.assertEqual(run("check", home=d).returncode, 2)

    def test_check_stealth_is_a_placeholder(self):
        with tempfile.TemporaryDirectory() as d:
            r = run("check", "--text", "The rate is 20% in 2026, officials said.", "--stealth", home=d)
            self.assertEqual(r.returncode, 0)
            self.assertIn("not implemented", r.stderr)

    def test_check_json_summary(self):
        with tempfile.TemporaryDirectory() as d:
            r = run("check", "--text", "Mayor Doe said \"we will keep every school open\" on 3 March 2026.", "--json", home=d)
            data = json.loads(r.stdout)
            self.assertEqual(data["status"], "OK")
            self.assertGreaterEqual(data["claims"], 1)

    def test_claims_json(self):
        r = run("claims", "--text", "The rate is 20%. I think it is unfair.", "--json")
        data = json.loads(r.stdout)
        self.assertEqual([c["type_guess"] for c in data], ["FACT", "OPINION"])

    def test_verify_selftest_and_quote_cli(self):
        self.assertEqual(run("selftest", script=VERIFY).returncode, 0)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.txt"
            f.write_text("He said: we will not raise taxes. Then he added a condition.", encoding="utf-8")
            r = run("quote", "--quote", "we will not raise taxes", "--source-file", str(f), script=VERIFY)
            self.assertIn("quote: EXACT", r.stdout)
            self.assertIn("READ THE CONTEXT", r.stdout)

    def test_template_is_json(self):
        r = run("template")
        self.assertEqual(json.loads(r.stdout)["schema_version"], "fnbf.report/1")

    def test_overflow_centrality_returns_clean_error(self):
        rep = json.loads((ROOT / "examples" / "sample-report.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            p1 = Path(d) / "big.json"
            rep["claims"][0]["centrality"] = 1e308
            p1.write_text(json.dumps(rep), encoding="utf-8")
            r = run("render", str(p1), "--force")
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("error:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            p2 = Path(d) / "inf.json"
            p2.write_text(p1.read_text(encoding="utf-8").replace("1e+308", "1e309"), encoding="utf-8")
            r = run("research", "from-report", str(p2), "--run", str(Path(d) / "run"))
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("error:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_verify_bad_files_and_spec_return_clean_error(self):
        with tempfile.TemporaryDirectory() as d:
            missing = str(Path(d) / "missing.txt")
            r = run("quote", "--quote", "x", "--source-file", missing, script=VERIFY)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("error:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            bad = Path(d) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            arr = Path(d) / "arr.json"
            arr.write_text("[]", encoding="utf-8")
            for spec in (missing, str(bad), str(arr)):
                r = run("check", "--spec", spec, script=VERIFY)
                self.assertEqual(r.returncode, 2, (spec, r.stderr))
                self.assertIn("error:", r.stderr)
                self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
