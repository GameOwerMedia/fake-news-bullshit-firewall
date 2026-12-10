"""Offline unit tests for Phase 3 media helpers. No ffmpeg, no OCR, no whisper."""
import os
import subprocess
import sys
import time
import tempfile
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


class HardeningTests(unittest.TestCase):
    def test_exiftool_disables_cwd_config(self):
        seen = []

        def fake_run(argv, timeout=120):
            seen.append(list(argv))
            return {"ok": True, "code": 0, "out": '[{"CreateDate": "2026:01:01 00:00:00"}]', "err": ""}

        info, _, _ = M.provenance(Path("clip.mp4"), {"exiftool": {"found": True, "path": "exiftool"}}, fake_run)
        self.assertEqual(seen[0][:3], ["exiftool", "-config", ""])
        self.assertIn("CreateDate", info["exiftool"])

    def test_ffmpeg_stages_clear_stale_files_and_fail_on_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            (work / "scene.txt").write_text("pts_time:1.0\nlavfi.scene_score=0.9\n", encoding="utf-8")
            (work / "audio.txt").write_text("pts_time:1.0\nlavfi.astats.Overall.RMS_level=-20.0\n", encoding="utf-8")
            (work / "kf_0001.jpg").write_bytes(b"\xff\xd8\xff")
            (work / "gray.raw").write_bytes(b"\x00" * (M.GRAY_W * M.GRAY_H))
            seen_files = []

            def fail_run(argv, timeout=900, cwd=None):
                seen_files.append(sorted(p.name for p in work.iterdir()))
                return {"ok": False, "code": 1, "out": "", "err": "ffmpeg failed"}

            st_scene, st_audio, st_kf = {}, {}, {}
            self.assertEqual(M.scene_scores(Path("a.mp4"), "ffmpeg", work, fail_run, 60, stage=st_scene), [])
            self.assertNotIn("scene.txt", seen_files[0])
            self.assertEqual(st_scene["status"], "failed")

            self.assertEqual(M.audio_levels(Path("a.mp4"), "ffmpeg", work, fail_run, 60, stage=st_audio), [])
            self.assertNotIn("audio.txt", seen_files[1])
            self.assertEqual(st_audio["status"], "failed")

            self.assertEqual(M.keyframes(Path("a.mp4"), "ffmpeg", work, fail_run, 60, 10, stage=st_kf), [])
            self.assertNotIn("kf_0001.jpg", seen_files[2])
            self.assertNotIn("gray.raw", seen_files[2])
            self.assertEqual(st_kf["status"], "failed")

    def test_run_media_records_failed_ffmpeg_stages(self):
        probe_out = '{"format": {"duration": "10.0", "size": "100"}, "streams": [{"codec_type": "video", "codec_name": "h264", "width": 640, "height": 360}, {"codec_type": "audio", "codec_name": "aac"}]}'

        def fake_runner(argv, **kw):
            if Path(argv[0]).stem == "ffprobe":
                return Proc(0, probe_out, "")
            return Proc(1, "", "ffmpeg boom")

        tools = {n: {"name": n, "found": n in ("ffmpeg", "ffprobe"), "path": n if n in ("ffmpeg", "ffprobe") else None} for n in M.MEDIA_TOOLS}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "clip.mp4"
            p.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            out = M.run_media(folder=Path(td) / "out", file=str(p), tools=tools, runner=fake_runner, ocr=False, transcribe=False)
            stages = out["media"]["stages"]
            self.assertEqual(stages["scene"]["status"], "failed")
            self.assertEqual(stages["audio"]["status"], "failed")
            self.assertEqual(stages["keyframes"]["status"], "failed")
            notices = "\n".join(out["media"]["notices"])
            self.assertIn("STAGE FAILED: scene-cut detection", notices)
            self.assertIn("STAGE FAILED: audio-level analysis", notices)
            self.assertIn("STAGE FAILED: keyframe extraction", notices)

    @unittest.skipUnless(os.name == "nt", "Windows Job Object test")
    def test_child_is_created_suspended_joined_to_the_job_and_then_resumed(self):
        import subprocess
        from unittest import mock
        seen = {}
        real_popen = subprocess.Popen

        def spy(argv, **kw):
            seen["flags"] = kw.get("creationflags", 0)
            return real_popen(argv, **kw)

        with mock.patch.object(M.subprocess, "Popen", spy):
            res = M.Runner()([sys.executable, "-S", "-c", "print('ran')"], timeout=300)
        self.assertTrue(res["ok"], res)
        self.assertIn("ran", res["out"])
        self.assertTrue(seen["flags"] & 0x00000004, "the child starts suspended, so it cannot start a grandchild before it is in the job")
        with mock.patch.object(M, "_resume_threads", return_value=False):
            res = M.Runner()([sys.executable, "-S", "-c", "print('never')"], timeout=300)
        self.assertFalse(res["ok"])
        self.assertNotIn("never", res["out"])

    @unittest.skipUnless(os.name == "nt", "Windows Job Object test")
    def test_runner_timeout_kills_grandchild_on_windows(self):
        import ctypes
        from ctypes import wintypes
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            pid_file = td_p / "grandchild.pid"
            err_file = td_p / "child.err"
            script = td_p / "child.py"
            script.write_text(
                "import subprocess, sys, time\n"
                "try:\n"
                "    p = subprocess.Popen([sys.executable, '-S', '-c', 'import time; time.sleep(60)'])\n"
                f"    with open({str(pid_file)!r}, 'w', encoding='utf-8') as f:\n"
                "        f.write(str(p.pid))\n"
                "    time.sleep(60)\n"
                "except BaseException as exc:\n"
                f"    with open({str(err_file)!r}, 'w', encoding='utf-8') as f:\n"
                "        f.write(repr(exc))\n"
                "    raise\n",
                encoding="utf-8",
            )
            real_popen = subprocess.Popen

            class Handshake(real_popen):
                """The time limit starts only after the child has written the pid of its grandchild: the wait for that file
                has a generous deadline, so a slow start on a loaded machine cannot fail the test, and nothing sleeps as proof."""
                def communicate(self, input=None, timeout=None):
                    deadline = time.monotonic() + 180
                    while time.monotonic() < deadline and not (pid_file.is_file() and pid_file.stat().st_size > 0):
                        if self.poll() is not None:
                            break
                        time.sleep(0.05)
                    return super().communicate(input, timeout=2)

            with mock.patch.object(M.FI, "BELOW_NORMAL", 0), mock.patch.object(M.subprocess, "Popen", Handshake):
                run = M.Runner()
                res = run([sys.executable, "-S", str(script)], timeout=600)
            self.assertFalse(res["ok"])
            self.assertIn("timeout", res["err"])
            err_txt = err_file.read_text(encoding="utf-8") if err_file.is_file() else ""
            self.assertTrue(pid_file.is_file(), f"child did not spawn grandchild before timeout: res={res} child_err={err_txt!r}")
            gpid = int(pid_file.read_text(encoding="utf-8").strip())
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k32.WaitForSingleObject.restype = wintypes.DWORD
            k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
            k32.TerminateProcess.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            k32.CloseHandle.restype = wintypes.BOOL
            h = k32.OpenProcess(0x00100001, False, gpid)  # SYNCHRONIZE | PROCESS_TERMINATE
            if h:
                try:
                    wait = k32.WaitForSingleObject(h, 60000)   # returns as soon as the process is gone
                    if wait != 0:
                        k32.TerminateProcess(h, 1)
                    self.assertEqual(wait, 0, f"grandchild process {gpid} survived Runner timeout")
                finally:
                    k32.CloseHandle(h)


if __name__ == "__main__":
    unittest.main()
