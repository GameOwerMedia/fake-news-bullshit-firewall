"""End-to-end: the synthetic fixture through the media pipeline. Skipped when ffmpeg, ffprobe or rapidocr is missing.

The fixture (examples/fixtures/fnbf-synthetic-fixture.mp4, made by make_synthetic_fixture.py with ffmpeg only) is fictional:
"Minister Fictus" says the full sentence first, a spliced shorter version later drops "not ... unless ...", and a fictional
news box (FNN) with a ticker repeats the short version. FNBF must flag the splice and the inset box. Speech-to-text is skipped
(the fixture has no voice). Set FNBF_SKIP_MEDIA_E2E=1 to skip this test on a slow machine.
"""
import importlib.util
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
import fnbf_media as M
import fnbf_render as R
import fnbf_schema as S

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "fixtures" / "fnbf-synthetic-fixture.mp4"
READY = (FIXTURE.is_file() and shutil.which("ffmpeg") and shutil.which("ffprobe")
         and importlib.util.find_spec("rapidocr") is not None and not os.environ.get("FNBF_SKIP_MEDIA_E2E"))


@unittest.skipUnless(READY, "needs the fixture, ffmpeg, ffprobe and rapidocr (optional tools)")
class SyntheticFixtureE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        tools = M.tool_paths(cfg={}, env=dict(os.environ))
        cls.out = M.run_media(folder=Path(cls.td.name), file=str(FIXTURE), transcribe=False, tools=tools)
        cls.rep = cls.out["report"]
        cls.hints = cls.out["media"]["hints"]
        cls.notices = cls.out["media"]["notices"]   # shown when an assertion fails, so a worker problem is visible in the log
        cls.stage = cls.out["media"]["stages"]["ocr"]

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_ocr_stage_completed_on_every_keyframe(self):
        """A slow or starved machine must fail HERE, by name, and not later as 'the text was not found' in four other tests.
        The product reports a stage that did not complete (timeout, engine error, engine warning with no text) as failed."""
        self.assertEqual(self.stage["status"], "ok", f"OCR stage {self.stage}; notices {self.notices}")
        self.assertEqual(self.stage["frames_failed"], 0, self.stage)
        self.assertGreater(self.stage["frames_with_text"], 0, self.stage)

    def test_report_is_valid(self):
        self.assertEqual(self.out["status"], "OK", self.notices)
        self.assertEqual(S.validate(self.rep), [])
        self.assertEqual(self.rep["subject"]["type"], "video")
        self.assertIn("SHORTER_VERSION_OF_EARLIER_WORDS", R.render_markdown(self.rep), self.notices)

    def test_both_versions_are_quote_claims(self):
        quotes = {c["quote"]: c for c in self.rep["claims"] if c["claim_type"] == "QUOTE"}
        full = next(c for q, c in quotes.items() if "unless" in q)
        short = next(c for q, c in quotes.items() if "unless" not in q and "raise taxes" in q)
        self.assertEqual(full["attribution"]["speaker"], "Minister Fictus")
        self.assertLess(full["media"]["start"], short["media"]["start"])
        self.assertTrue(any("unless" in x["text"] for x in short["media"]["context"]["before"]))

    def test_splice_is_flagged(self):
        h = next(h for h in self.hints if h["kind"] == "SHORTER_VERSION_OF_EARLIER_WORDS")
        self.assertTrue(h["negation_removed"])
        self.assertIn("not", h["removed"])
        self.assertEqual(h["suggests"], "OUT_OF_CONTEXT_QUOTE")
        self.assertTrue(any(x["kind"] == "EDIT_INSIDE_QUOTE" for x in self.hints))

    def test_picture_in_picture_and_ticker(self):
        pip = next(h for h in self.hints if h["kind"] == "PICTURE_IN_PICTURE")
        x, y, w, h = pip["box"]
        self.assertAlmostEqual(x, 360, delta=16)
        self.assertAlmostEqual(y, 40, delta=16)
        self.assertAlmostEqual(w, 240, delta=24)
        self.assertGreaterEqual(pip["start"], 21.5)
        self.assertLessEqual(pip["start"], 23.0)
        self.assertTrue(any(h["kind"] == "NEWS_TICKER" for h in self.hints))
        self.assertTrue(any(h["kind"] == "QUOTE_IN_NEWS_OVERLAY" for h in self.hints))

    def test_hints_never_set_a_verdict(self):
        for c in self.rep["claims"]:
            self.assertEqual(c["manipulation"], [])
            self.assertIn(c["verdict"], ("UNCHECKED", "NOT_A_CLAIM"))
        self.assertTrue(any("exiftool" in n for n in self.out["media"]["notices"]) or M.tool_paths(cfg={})["exiftool"]["found"])


FFMPEG_READY = bool(FIXTURE.is_file() and shutil.which("ffmpeg") and shutil.which("ffprobe") and not os.environ.get("FNBF_SKIP_MEDIA_E2E"))


@unittest.skipUnless(FFMPEG_READY, "needs the fixture, ffmpeg and ffprobe")
class SyntheticFixtureWithoutOcr(unittest.TestCase):
    """The cheap media path for CI: the stored fixture, ffmpeg and ffprobe only; no OCR, no speech model, no network."""

    def test_probe_cuts_and_keyframes(self):
        with tempfile.TemporaryDirectory() as td:
            tools = M.tool_paths(cfg={}, env=dict(os.environ))
            out = M.run_media(folder=Path(td), file=str(FIXTURE), transcribe=False, ocr=False, tools=tools)
            media = out["media"]
            self.assertEqual(out["status"], "OK")
            self.assertEqual(S.validate(out["report"]), [])
            self.assertEqual((media["probe"]["video"]["width"], media["probe"]["video"]["height"]), (640, 360))
            self.assertGreater(media["duration"], 30)
            self.assertGreaterEqual(len(media["keyframes"]), 5)
            self.assertGreaterEqual(len(media["cuts"]), 3)


if __name__ == "__main__":
    unittest.main()
