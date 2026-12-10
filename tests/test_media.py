"""Offline unit tests for Phase 3 media helpers. No ffmpeg, no OCR, no whisper."""
import unittest
from pathlib import Path

import helpers  # noqa: F401
import fnbf_media as M
import fnbf_schema as S


class TargetTests(unittest.TestCase):
    def test_hosts_and_files(self):
        self.assertTrue(M.is_media_target(url="https://www.youtube.com/watch?v=abc"))
        self.assertTrue(M.is_media_target(url="https://youtu.be/abc"))
        self.assertTrue(M.is_media_target(file="clip.mp4"))
        self.assertTrue(M.is_media_target(subject_type="video"))
        self.assertFalse(M.is_media_target(url="https://news.example.com/a"))
        self.assertFalse(M.is_media_target(file="article.txt"))


class GateTests(unittest.TestCase):
    def test_private_and_age(self):
        st, why, _ = M.public_gate({"availability": "private"})
        self.assertEqual(st, "BLOCKED_BY_SITE")
        st, why, _ = M.public_gate({"age_limit": 18})
        self.assertEqual(st, "BLOCKED_BY_SITE")
        st, notes = M.public_gate({"availability": "unlisted", "duration": 10})[0], M.public_gate({"availability": "unlisted"})[2]
        self.assertEqual(st, "OK")
        self.assertTrue(any("unlisted" in n for n in notes))


class PictureTests(unittest.TestCase):
    def test_dhash_stable(self):
        g = bytes([i % 256 for i in range(320 * 180)])
        self.assertEqual(len(M.dhash(g)), 16)
        self.assertEqual(M.dhash(g), M.dhash(g))
        self.assertEqual(M.hamming(M.dhash(g), M.dhash(g)), 0)

    def test_find_boxes_on_drawn_border(self):
        # a solid grey field with a white-bordered dark inset, scaled to 320x180
        w, h = 320, 180
        g = bytearray([40] * (w * h))
        x0, y0, x1, y1 = 180, 20, 300, 90
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                g[y * w + x] = 90
        for y in range(y0, y1 + 1):
            for x in (x0, x0 + 1, x1 - 1, x1):
                g[y * w + x] = 220
        for x in range(x0, x1 + 1):
            for y in (y0, y0 + 1, y1 - 1, y1):
                g[y * w + x] = 220
        boxes = M.find_boxes(bytes(g))
        self.assertTrue(boxes, "expected at least one inset")
        bx = boxes[0]
        self.assertAlmostEqual(bx[0], x0, delta=6)
        self.assertAlmostEqual(bx[2], x1, delta=6)


class CutAudioTests(unittest.TestCase):
    def test_cuts(self):
        scores = [(0.0, 0.0), (1.0, 0.01), (2.0, 0.5), (3.0, 0.01), (4.0, 0.09)]
        cuts = M.detect_cuts(scores)
        kinds = {c["kind"] for c in cuts}
        self.assertIn("cut", kinds)
        self.assertTrue(any(c["t"] == 2.0 for c in cuts))

    def test_audio_gap_and_jump(self):
        # 50 ms windows: sound, silence, louder sound
        levels = [(i * 0.05, -20.0) for i in range(20)]
        levels += [(1.0 + i * 0.05, -70.0) for i in range(8)]
        levels += [(1.4 + i * 0.05, -10.0) for i in range(20)]
        ev = M.audio_events(levels)
        self.assertTrue(any(e["kind"] == "audio gap" for e in ev))


class SpliceHintTests(unittest.TestCase):
    def test_shorter_version_flags_negation(self):
        full = {"text": "Minister Fictus: We will not raise taxes next year unless the crisis gets much worse.",
                "start": 6.0, "end": 14.0, "source": "ocr subtitle", "zone": "subtitle", "frames": ["a.jpg"]}
        short = {"text": "Minister Fictus: We will raise taxes next year.",
                 "start": 18.0, "end": 22.0, "source": "ocr subtitle", "zone": "subtitle", "frames": ["b.jpg"]}
        claims = M.build_claims([full, short], 10, [{"t": 19.8, "kind": "abrupt change (possible jump cut)", "score": 0.09}])
        self.assertEqual(len([c for c in claims if c["claim_type"] == "QUOTE"]), 2)
        hints = M.quote_hints(claims, [full, short],
                              [{"t": 19.8, "kind": "abrupt change (possible jump cut)", "score": 0.09},
                               {"t": 19.9, "kind": "audio gap", "note": "0.3 s"}], [])
        kinds = {h["kind"] for h in hints}
        self.assertIn("SHORTER_VERSION_OF_EARLIER_WORDS", kinds)
        hit = next(h for h in hints if h["kind"] == "SHORTER_VERSION_OF_EARLIER_WORDS")
        self.assertTrue(hit["negation_removed"])
        self.assertEqual(hit["suggests"], "OUT_OF_CONTEXT_QUOTE")
        short_claim = next(c for c in claims if "We will raise" in c["quote"])
        self.assertTrue(any(h["kind"] == "SHORTER_VERSION_OF_EARLIER_WORDS" for h in short_claim["hints"]))
        self.assertTrue(short_claim["media"]["context"]["before"])

    def test_removed_words(self):
        self.assertEqual(M.removed_words(["we", "will", "not", "raise", "taxes"], ["we", "will", "raise", "taxes"]), ["not"])
        self.assertIsNone(M.removed_words(["a", "b"], ["a", "c"]))


class PlansTests(unittest.TestCase):
    def test_reverse_and_earliest(self):
        frames = [{"file": "kf_0001.jpg", "t": 0.0, "dhash": "0123456789abcdef"},
                  {"file": "kf_0002.jpg", "t": 4.0, "dhash": "fedcba9876543210"}]
        plan = M.reverse_image_plan(frames, [{"t": 4.0, "kind": "cut"}], "https://i.ytimg.com/vi/x/hqdefault.jpg")
        self.assertIn("TinEye", plan["thumbnail"]["lookups"])
        self.assertTrue(plan["thumbnail"]["lookups"]["TinEye"].startswith("https://tineye.com/search?url="))
        steps = M.earliest_plan("https://youtu.be/x", "2024-01-01", ["we will raise taxes"])
        self.assertTrue(any("web.archive.org" in s["url"] for s in steps if s["url"]))


class YtdlpArgTests(unittest.TestCase):
    def test_no_cookie_flags(self):
        self.assertIn("--no-cookies", M.YTDLP_BASE)
        self.assertNotIn("--cookies", " ".join(M.YTDLP_BASE))


class MissingToolsTests(unittest.TestCase):
    def test_graceful_when_tools_absent(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            out = M.run_media(folder=Path(td), file=str(Path(td) / "missing.mp4"),
                              tools={n: {"name": n, "found": False, "path": None} for n in M.MEDIA_TOOLS})
            self.assertEqual(out["status"], "REFUSED")  # file does not exist
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "empty.mp4"
            p.write_bytes(b"not a real media file")
            tools = {n: {"name": n, "found": False, "path": None} for n in M.MEDIA_TOOLS}
            out_dir = Path(td) / "out"
            out_dir.mkdir()
            out = M.run_media(folder=out_dir, file=str(p), tools=tools)
            self.assertEqual(out["status"], "TOOLS_MISSING")
            self.assertTrue(any("ffmpeg" in n for n in out["media"]["notices"]))
            self.assertEqual(S.validate(out["report"]), [])


class Proc:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


class YtdlpRunTests(unittest.TestCase):
    """yt-dlp through a fake runner: nothing is executed, nothing goes to the network."""

    def run_with(self, proc):
        import tempfile
        calls = []

        def runner(argv, **kw):
            calls.append((argv, kw))
            return proc
        tools = {n: {"name": n, "found": n == "yt-dlp", "path": n if n == "yt-dlp" else None} for n in M.MEDIA_TOOLS}
        with tempfile.TemporaryDirectory() as td:
            out = M.run_media(folder=Path(td), url="https://www.youtube.com/watch?v=x", ignore_robots=True, tools=tools, runner=runner,
                              url_guard=lambda u: None)  # offline: the DNS check of the address guard has its own tests (test_netguard.py)
        return out, calls

    def test_sign_in_error_is_blocked(self):
        out, calls = self.run_with(Proc(1, "", "ERROR: Sign in to confirm your age. This video may be inappropriate for some users."))
        self.assertEqual(out["status"], "BLOCKED_BY_SITE")
        argv = calls[0][0]
        self.assertIn("--ignore-config", argv)
        self.assertIn("--no-cookies", argv)
        self.assertFalse(any(a.startswith("--cookies") or "browser" in a for a in argv))
        self.assertEqual(S.validate(out["report"]), [])
        self.assertNotIn("PATH_SECRET", calls[0][1]["env"])

    def test_private_metadata_is_blocked_before_download(self):
        out, calls = self.run_with(Proc(0, '{"id": "x", "title": "t", "availability": "private"}'))
        self.assertEqual(out["status"], "BLOCKED_BY_SITE")
        self.assertEqual(len(calls), 1)  # no download attempt

    def test_child_env_has_no_tokens(self):
        env = M.child_env({"PATH": "p", "GITHUB_TOKEN": "x", "FNBF_GOOGLE_FACTCHECK_KEY": "y"})
        self.assertEqual(env["PATH"], "p")
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("FNBF_GOOGLE_FACTCHECK_KEY", env)
        self.assertEqual(env["HF_HUB_OFFLINE"], "1")


if __name__ == "__main__":
    unittest.main()
