"""The OCR stage reports what happened. A slow, starved or failing engine is a FAILED STAGE, never "the video has no text".

Background (10.12.2026): in one full single-process run the four fixture-dependent media tests failed once with "OCR read
nothing" and passed on a repeat. Measured since: the OCR worker runs at below-normal priority and, on the development machine,
takes about 75 s per frame when idle and more than 375 s per frame when two busy processes per core compete with it; rapidocr
turns its own engine errors into an empty result plus a logged warning. The fixes are the ones tested here: a time budget that
scales with the number of keyframes, a worker that names every frame that failed or came back empty with an engine warning,
and a stage record in the report. No test here retries anything.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401
import fnbf_media as M
import fnbf_schema as S
from helpers import ROOT, SCRIPTS

FIXTURE = ROOT / "examples" / "fixtures" / "fnbf-synthetic-fixture.mp4"
FFMPEG_READY = bool(FIXTURE.is_file() and shutil.which("ffmpeg") and shutil.which("ffprobe") and not os.environ.get("FNBF_SKIP_MEDIA_E2E"))


class Budget(unittest.TestCase):
    def test_scales_with_frames_and_is_bounded(self):
        self.assertEqual(M.ocr_budget(1, {}), 600)
        self.assertEqual(M.ocr_budget(17, {}), 17 * 150)        # the fixture run: more than the old fixed 1800 s
        self.assertGreater(M.ocr_budget(17, {}), 1800)
        self.assertEqual(M.ocr_budget(100000, {}), M.OCR_BUDGET_MAX)

    def test_override_and_bad_values(self):
        self.assertEqual(M.ocr_budget(10, {"FNBF_OCR_SECONDS_PER_FRAME": "300"}), 3000)
        self.assertEqual(M.ocr_budget(10, {"FNBF_OCR_SECONDS_PER_FRAME": "banana"}), 1500)
        self.assertEqual(M.ocr_budget(10, {"FNBF_OCR_SECONDS_PER_FRAME": "1"}), 600)        # floored at 10 s a frame, then at 600 s


class StageRecord(unittest.TestCase):
    def test_ok_no_text_and_failed_are_three_different_things(self):
        ok = M.ocr_stage({"frames": {"a": [{"text": "x"}], "b": []}, "failed": {}}, 2, 600)
        self.assertEqual((ok["status"], ok["frames_with_text"]), ("ok", 1))
        self.assertEqual(M.ocr_notice(ok), "")
        none = M.ocr_stage({"frames": {"a": [], "b": []}, "failed": {}}, 2, 600)
        self.assertEqual(none["status"], "no-text")
        self.assertIn("result only for these keyframes", M.ocr_notice(none))
        bad = M.ocr_stage({"frames": {"a": []}, "failed": {"b": "engine warning and no text: x"}}, 2, 600)
        self.assertEqual(bad["status"], "failed")
        self.assertIn("STAGE FAILED", M.ocr_notice(bad))
        self.assertIn("not a finding that the video has no text", M.ocr_notice(bad))

    def test_frames_the_worker_never_reported_count_as_failed(self):
        st = M.ocr_stage({"frames": {"a": [{"text": "x"}]}, "failed": {}}, 3, 600)
        self.assertEqual((st["status"], st["frames_failed"]), ("failed", 2))

    def test_warnings_with_no_text_are_a_failed_stage(self):
        st = M.ocr_stage({"frames": {"kf_0001.jpg": []}, "failed": {}, "warnings": ["ERROR: model failed"]}, 1, 600)
        self.assertEqual((st["status"], st["frames_failed"]), ("failed", 1))
        self.assertIn("model failed", st["detail"])
        self.assertIn("STAGE FAILED", M.ocr_notice(st))

    def test_run_worker_clears_stale_output_and_ignores_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "ocr.json"
            out.write_text('{"frames": {"kf_0001.jpg": []}, "failed": {}}', encoding="utf-8")
            existed_during_run = []

            def fail_run(argv, timeout=60):
                existed_during_run.append(out.is_file())
                return {"ok": False, "code": 1, "out": "", "err": "timeout after 60s"}

            res, err = M.run_worker("ocr", [td], out, fail_run, timeout=60)
            self.assertEqual(existed_during_run, [False])
            self.assertIsNone(res)
            self.assertIn("timeout", err)

            def fail_after_writing(argv, timeout=60):
                out.write_text('{"frames": {"kf_0001.jpg": []}, "failed": {}}', encoding="utf-8")
                return {"ok": False, "code": 3, "out": "", "err": "worker crashed"}

            res2, err2 = M.run_worker("ocr", [td], out, fail_after_writing, timeout=60)
            self.assertIsNone(res2)
            self.assertIn("crashed", err2)


FAKE_RAPIDOCR = textwrap.dedent('''
    import logging
    class _R:
        def __init__(self, boxes=(), txts=(), scores=()):
            self.boxes, self.txts, self.scores = list(boxes), list(txts), list(scores)
    class RapidOCR:
        def __call__(self, path):
            name = path.replace("\\\\", "/").rsplit("/", 1)[-1]
            if name == "kf_0001.jpg":
                return _R([[[0, 0], [10, 0], [10, 5], [0, 5]]], ["HELLO"], [0.9])
            if name == "kf_0002.jpg":
                logging.getLogger("RapidOCR").warning("onnx session failed, returning empty output")
                return _R()
            if name == "kf_0003.jpg":
                raise RuntimeError("engine blew up")
            return _R()          # kf_0004: a genuine empty frame, no warning
''')


class WorkerReportsEveryFailure(unittest.TestCase):
    def test_empty_with_a_warning_and_a_raise_are_named_and_a_clean_empty_is_not(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pkg = td / "fake" / "rapidocr"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text(FAKE_RAPIDOCR, encoding="utf-8")
            frames = td / "frames"
            frames.mkdir()
            for i in range(1, 5):
                (frames / f"kf_{i:04d}.jpg").write_bytes(b"\xff\xd8\xff")
            out = td / "o.json"
            env = dict(os.environ, PYTHONPATH=str(td / "fake"), PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.run([sys.executable, "-B", str(SCRIPTS / "fnbf_media_worker.py"), "ocr", str(out), str(frames)],
                               env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr)
            res = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(sorted(res["failed"]), ["kf_0002.jpg", "kf_0003.jpg"])
            self.assertIn("engine warning and no text", res["failed"]["kf_0002.jpg"])
            self.assertIn("RuntimeError", res["failed"]["kf_0003.jpg"])
            self.assertEqual([r["text"] for r in res["frames"]["kf_0001.jpg"]], ["HELLO"])
            self.assertEqual(res["frames"]["kf_0004.jpg"], [])      # a clean empty frame stays empty and is not a failure
            st = M.ocr_stage(res, 4, 600)
            self.assertEqual((st["status"], st["frames_failed"], st["frames_with_text"]), ("failed", 2, 1))

    def test_startup_warning_with_empty_frames_is_reported_as_failed(self):
        fake = textwrap.dedent('''
            import logging
            class _R:
                boxes, txts, scores = [], [], []
            class RapidOCR:
                def __init__(self):
                    logging.getLogger("RapidOCR").error("model failed to load")
                def __call__(self, path):
                    return _R()
        ''')
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pkg = td / "fake" / "rapidocr"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text(fake, encoding="utf-8")
            frames = td / "frames"
            frames.mkdir()
            (frames / "kf_0001.jpg").write_bytes(b"\xff\xd8\xff")
            out = td / "o.json"
            env = dict(os.environ, PYTHONPATH=str(td / "fake"), PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.run([sys.executable, "-B", str(SCRIPTS / "fnbf_media_worker.py"), "ocr", str(out), str(frames)],
                               env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr)
            res = json.loads(out.read_text(encoding="utf-8"))
            self.assertIn("kf_0001.jpg", res["failed"])
            st = M.ocr_stage(res, 1, 600)
            self.assertEqual((st["status"], st["frames_failed"]), ("failed", 1))


@unittest.skipUnless(FFMPEG_READY, "needs the fixture, ffmpeg and ffprobe")
class ProductPath(unittest.TestCase):
    """run_media with a worker that fails, times out or finds nothing: the report says so in its limitations and stages."""

    def run_with(self, worker_result):
        tools = M.tool_paths(cfg={}, env=dict(os.environ))
        tools["rapidocr"] = dict(tools["rapidocr"], found=True)
        seen = {}

        def fake_worker(mode, args, out_json, run, timeout):
            seen["timeout"] = timeout
            return worker_result

        with tempfile.TemporaryDirectory() as td, mock.patch.object(M, "run_worker", fake_worker):
            out = M.run_media(folder=Path(td), file=str(FIXTURE), transcribe=False, tools=tools)
        return out, seen

    def test_a_timeout_is_a_failed_stage_with_the_budget_in_the_message(self):
        out, seen = self.run_with((None, "timeout after 2550s"))
        st = out["media"]["stages"]["ocr"]
        self.assertEqual(st["status"], "failed")
        self.assertEqual(st["budget_seconds"], seen["timeout"])
        self.assertGreater(seen["timeout"], 1800)
        lim = " ".join(out["report"]["limitations"])
        self.assertIn("STAGE FAILED: OCR did not complete (timeout after", lim)
        self.assertTrue(out["report"]["needs_human"])
        self.assertEqual(S.validate(out["report"]), [])

    def test_a_clean_empty_result_is_labelled_no_text_not_failure(self):
        out, _ = self.run_with(({"engine": "rapidocr", "frames": {}, "failed": {}}, ""))
        # no frame was reported at all: that is a failed stage, because the engine did not account for its keyframes
        self.assertEqual(out["media"]["stages"]["ocr"]["status"], "failed")
        frames = {f["file"]: [] for f in out["media"]["keyframes"]}
        out, _ = self.run_with(({"engine": "rapidocr", "frames": frames, "failed": {}}, ""))
        self.assertEqual(out["media"]["stages"]["ocr"]["status"], "no-text")
        self.assertNotIn("STAGE FAILED", " ".join(out["report"]["limitations"]))
        self.assertIn("found no on-screen text", " ".join(out["report"]["limitations"]))

    def test_ocr_off_leaves_no_stage(self):
        tools = M.tool_paths(cfg={}, env=dict(os.environ))
        with tempfile.TemporaryDirectory() as td:
            out = M.run_media(folder=Path(td), file=str(FIXTURE), transcribe=False, ocr=False, tools=tools)
        self.assertNotIn("ocr", out["media"]["stages"])


if __name__ == "__main__":
    unittest.main()
