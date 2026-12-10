"""Phase 3 defaults: borderless insets, keeping or deleting the downloaded media. Offline, no tools run."""
import json
import random
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
import fnbf_media as M

W, H = 320, 180


def frame(inset=True, flat_box=False, seed=1):
    rnd = random.Random(seed)
    g = bytearray([60] * (W * H))
    if inset:  # textured picture inside, no drawn border
        for y in range(20, 100):
            for x in range(190, 300):
                g[y * W + x] = 140 + rnd.randint(-40, 40)
    if flat_box:  # a solid shape: not an inset
        for y in range(60, 150):
            for x in range(30, 130):
                g[y * W + x] = 200
    return bytes(g)


class BorderlessInsetTests(unittest.TestCase):
    def test_textured_region_is_found(self):
        found = M.find_insets(frame())
        self.assertTrue(found)
        x0, y0, x1, y1, _ = found[0]
        self.assertAlmostEqual(x0, 190, delta=4)
        self.assertAlmostEqual(y1, 100, delta=4)

    def test_flat_shape_is_not_an_inset(self):
        self.assertEqual(M.find_insets(frame(inset=False, flat_box=True)), [])

    def test_persistent_track_with_motion(self):
        frames = [{"file": f"kf_{i}.jpg", "t": 2.0 * i, "w": 640, "h": 360, "gray": frame(seed=i)} for i in range(3)]
        ov = M.overlays(frames)
        self.assertEqual(len(ov), 1)
        self.assertEqual(ov[0]["kind"], "inset region (no border)")
        self.assertGreater(ov[0]["motion"]["inside"], ov[0]["motion"]["outside"])

    def test_single_frame_inset_needs_persistence(self):
        frames = [{"file": "a.jpg", "t": 0.0, "w": 640, "h": 360, "gray": frame()},
                  {"file": "b.jpg", "t": 2.0, "w": 640, "h": 360, "gray": frame(inset=False)}]
        self.assertEqual(M.overlays(frames), [])


class Proc:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


def fake_runner(argv, **kw):
    name = Path(argv[0]).stem
    if name == "yt-dlp" and "--dump-single-json" in argv:
        return Proc(0, json.dumps({"id": "x", "title": "Public clip", "availability": "public", "duration": 5}))
    if name == "yt-dlp":
        out = argv[argv.index("-o") + 1].replace("%(ext)s", "mp3")
        Path(out).write_bytes(b"fake audio bytes")
        return Proc(0)
    if name == "ffprobe":
        return Proc(0, json.dumps({"format": {"duration": "5.0", "size": "16"},
                                   "streams": [{"codec_type": "audio", "codec_name": "mp3", "sample_rate": "44100", "channels": 2}]}))
    return Proc(0)  # ffmpeg passes write nothing: no levels, no frames


class KeepMediaTests(unittest.TestCase):
    def run_it(self, keep):
        tools = {n: {"name": n, "found": n in ("yt-dlp", "ffmpeg", "ffprobe"), "path": n} for n in M.MEDIA_TOOLS}
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        out = M.run_media(folder=Path(td.name), url="https://www.youtube.com/watch?v=x", ignore_robots=True, tools=tools,
                          runner=fake_runner, keep_media=keep, url_guard=lambda u: None)  # offline: no DNS
        return out, Path(td.name)

    def test_kept_by_default_with_sha256(self):
        out, folder = self.run_it(True)
        self.assertEqual(out["status"], "OK")
        self.assertTrue(out["media"]["file"]["kept"])
        self.assertEqual(len(out["media"]["file"]["sha256"]), 64)
        self.assertTrue(list((folder / "media").glob("media.*")))

    def test_no_keep_media_deletes_the_download(self):
        out, folder = self.run_it(False)
        self.assertFalse(out["media"]["file"]["kept"])
        self.assertEqual(list((folder / "media").glob("media.*")), [])
        self.assertTrue(any("--no-keep-media" in x for x in out["report"]["limitations"]))

    def test_user_file_is_never_deleted(self):
        tools = {n: {"name": n, "found": n in ("ffmpeg", "ffprobe"), "path": n} for n in M.MEDIA_TOOLS}
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "mine.mp3"
            f.write_bytes(b"x")
            (Path(td) / "out").mkdir()
            M.run_media(folder=Path(td) / "out", file=str(f), tools=tools, runner=fake_runner, keep_media=False)
            self.assertTrue(f.is_file())


if __name__ == "__main__":
    unittest.main()
