"""`fnbf.py family`: print or store the bf.verdict/1 block. Offline."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, claim, sample

import fnbf
import fnbf_schema as S


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fnbf.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class FamilyCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "report.json"

    def put(self, rep):
        self.path.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")

    def test_prints_the_block_and_leaves_the_file_alone(self):
        src = (ROOT / "examples" / "sample-report.json").read_bytes()
        self.path.write_bytes(src)
        code, out, _ = run("family", str(self.path))
        self.assertEqual(code, 0)
        b = json.loads(out)
        self.assertEqual((b["firewall"], b["version"], b["level"], b["label"]), ("fnbf", fnbf.__version__, 824, None))
        self.assertEqual(self.path.read_bytes(), src)

    def test_write_stores_a_block_that_validates_and_can_be_written_again(self):
        self.put(sample())
        code, out, _ = run("family", str(self.path), "--write")
        self.assertEqual(code, 0)
        self.assertIn("level 824", out)
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(S.validate(stored, final=True), [])
        self.assertEqual(stored["family"]["level"], 824)
        self.assertEqual(run("family", str(self.path), "--write")[0], 0)   # a stored block does not feed itself
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["family"], stored["family"])

    def test_a_hand_edit_makes_the_stored_block_stale_and_write_repairs_it(self):
        self.put(sample())
        run("family", str(self.path), "--write")
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        claim(stored, "C2")["rationale"] = "Edited by hand after the block was written."
        self.put(stored)
        code, out, _ = run("validate", str(self.path))
        self.assertEqual(code, 1)
        self.assertIn("stale", out)
        self.assertEqual(run("family", str(self.path), "--write")[0], 0)
        self.assertEqual(run("validate", str(self.path), "--final")[0], 0)

    def test_write_refuses_a_draft(self):
        rep = sample()
        claim(rep, "C2")["verdict"], claim(rep, "C2")["confidence"], claim(rep, "C2")["evidence"] = "UNCHECKED", "LOW", []
        self.put(rep)
        code, _, err = run("family", str(self.path), "--write")
        self.assertEqual(code, 2)
        self.assertIn("final", err)
        self.assertNotIn("family", json.loads(self.path.read_text(encoding="utf-8")))
        self.assertEqual(run("family", str(self.path))[0], 0)   # printing a draft's block is fine

    def test_a_missing_file_and_an_invalid_report_are_one_clear_line(self):
        code, _, err = run("family", str(self.path))
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        self.put({"schema_version": "nope"})
        code, _, err = run("family", str(self.path))
        self.assertEqual(code, 2)
        self.assertIn("not a", err)

    def test_save_keeps_a_stored_block_fresh_for_a_final_report_and_drops_it_for_a_draft(self):
        rep = sample()
        rep["family"] = {"stale": True}
        fnbf._save(self.path, rep)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["family"]["level"], 824)
        draft = sample()
        draft["family"] = {"stale": True}
        claim(draft, "C2")["verdict"], claim(draft, "C2")["confidence"], claim(draft, "C2")["evidence"] = "UNCHECKED", "LOW", []
        fnbf._save(self.path, draft)
        self.assertNotIn("family", json.loads(self.path.read_text(encoding="utf-8")))

    def test_save_adds_no_block_to_a_report_that_had_none(self):
        fnbf._save(self.path, sample())
        self.assertNotIn("family", json.loads(self.path.read_text(encoding="utf-8")))

    def test_the_level_command_and_render_ignore_the_block(self):
        self.put(sample())
        run("family", str(self.path), "--write")
        code, out, _ = run("level", str(self.path))
        self.assertEqual(code, 0)
        self.assertIn("824 / 999", out)
        self.assertEqual(run("render", str(self.path))[0], 0)


if __name__ == "__main__":
    unittest.main()
