"""`fnbf.py screenshot` and the MCP tool check_screenshot: hints for a fictional, script-drawn screenshot. Offline (sockets blocked); the OCR is a JSON fixture."""
import base64
import contextlib
import datetime as dt
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, claim, sample

import fnbf
import fnbf_mcp
import fnbf_render
import fnbf_schema as S
import fnbf_screenshot as SH
import screenshot_fixtures as FX

TODAY = dt.date(2026, 12, 11)
A_CYR = "\N{CYRILLIC SMALL LETTER A}"
ZWSP = "\N{ZERO WIDTH SPACE}"
CHECK = "\N{WHITE HEAVY CHECK MARK}"
CLEAN_LINES = ["Jane Roe", "@jane_roe", "The council will vote on the bridge budget tomorrow evening.", "3:45 PM Mar 4, 2026", "1.2K views", "340 likes", "55 reposts"]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fnbf.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        def refuse(*a, **k):
            raise AssertionError("the screenshot check must not open a socket")
        real = socket.socket.connect
        socket.socket.connect = refuse
        self.addCleanup(setattr, socket.socket, "connect", real)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def file(self, name, data):
        p = self.dir / name
        p.write_bytes(data)
        return p

    def png(self, **kw):
        return self.file("shot.png", FX.png(FX.mock_post(), **kw))

    def check(self, path=None, lines=CLEAN_LINES, **kw):
        res = SH.analyze(path or self.png(), ocr_json={"lines": lines} if lines is not None else None, use_ocr=False, today=TODAY, **kw)
        return res

    def kinds(self, res):
        return {h["kind"] for h in res["check"]["hints"]}


class ReadingTheFile(Base):
    def test_a_png_gives_size_hash_text_chunks_and_time(self):
        p = self.png(text={"Software": "Android screenshot"}, time=(2026, 3, 4), ztxt={"Comment": "kept"})
        info = SH.read_image(p)
        self.assertEqual((info["type"], info["width"], info["height"]), ("PNG", 1080, 1920))
        self.assertRegex(info["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(info["text"]["Software"], "Android screenshot")
        self.assertEqual(info["text"]["Comment"], "kept")
        self.assertEqual(info["modified"], "2026-03-04")

    def test_exif_in_png_jpeg_and_webp(self):
        blob = FX.tiff({0x0131: "Canva", 0x0110: "Pixel"}, {0x9003: "2026:03:04 10:00:00"})
        for name, data in (("a.png", FX.png(FX.mock_post(40, 40), exif=blob)), ("a.jpg", FX.jpeg_header(1080, 1920, exif=blob)), ("a.webp", FX.webp_header(1080, 1920, exif=blob))):
            info = SH.read_image(self.file(name, data))
            self.assertEqual(info["exif"]["Software"], "Canva", name)
            self.assertEqual(info["exif"]["DateTimeOriginal"], "2026:03:04 10:00:00", name)
            self.assertEqual(SH.metadata_date(info), "2026-03-04", name)

    def test_dimensions_of_every_type(self):
        self.assertEqual(SH.read_image(self.file("a.jpg", FX.jpeg_header(700, 900)))["width"], 700)
        self.assertEqual(SH.read_image(self.file("a.webp", FX.webp_header(700, 900)))["height"], 900)
        info = SH.read_image(self.file("a.gif", FX.gif_header(300, 200)))
        self.assertEqual((info["type"], info["width"], info["height"]), ("GIF", 300, 200))

    def test_xmp_and_photoshop_blocks_are_seen(self):
        xmp = '<x:xmpmeta><rdf:Description xmp:CreatorTool="Adobe Photoshop 25" xmp:CreateDate="2026-02-01T10:00:00"/></x:xmpmeta>'
        info = SH.read_image(self.file("a.jpg", FX.jpeg_header(10, 10, xmp=xmp, photoshop=True)))
        self.assertEqual(info["xmp"]["CreatorTool"], "Adobe Photoshop 25")
        self.assertEqual(SH.metadata_date(info), "2026-02-01")
        self.assertIn("Editor", info["xmp"])

    def test_the_type_comes_from_the_content_not_the_name(self):
        info = SH.read_image(self.file("looks-like.txt", FX.png(FX.mock_post(40, 40))))
        self.assertEqual(info["type"], "PNG")
        with self.assertRaises(SH.ScreenshotError):
            SH.read_image(self.file("shot.png", b"this is text, not an image"))

    def test_bad_files_are_one_clear_error(self):
        with self.assertRaises(SH.ScreenshotError):
            SH.read_image(self.dir / "missing.png")
        with self.assertRaises(SH.ScreenshotError):
            SH.read_image(self.dir)
        real = SH.MAX_IMAGE_BYTES
        SH.MAX_IMAGE_BYTES = 100
        self.addCleanup(setattr, SH, "MAX_IMAGE_BYTES", real)
        with self.assertRaises(SH.ScreenshotError):
            SH.read_image(self.png())

    def test_damaged_headers_never_crash(self):
        good = FX.png(FX.mock_post(40, 40), text={"Software": "x"})
        for cut in (9, 20, 33, 45, 60):
            try:
                SH.read_image(self.file("cut.png", good[:cut]))
            except SH.ScreenshotError:
                pass
        for blob in (b"\xff\xd8\xff\xe1\x00", b"\xff\xd8\xff\xc0\xff\xff", b"RIFF\x00\x00\x00\x00WEBPVP8X\xff\xff\xff\xff", b"GIF89a\x01"):
            try:
                SH.read_image(self.file("x.bin", blob))
            except SH.ScreenshotError:
                pass

    def test_a_compression_bomb_in_a_text_chunk_is_cut(self):
        import zlib
        bomb = zlib.compress(b"A" * 50_000_000)
        body = b"Comment\x00\x00" + bomb
        import struct
        chunk = struct.pack(">I", len(body)) + b"zTXt" + body + b"\x00\x00\x00\x00"
        data = FX.png(FX.mock_post(40, 40), extra=chunk)
        info = SH.read_image(self.file("bomb.png", data))
        self.assertLessEqual(len(info["text"].get("Comment", "")), 500)


class Hints(Base):
    def test_a_plain_screenshot_with_a_known_platform_passes(self):
        res = self.check(claimed_url="https://x.com/jane_roe/status/1", claimed_date="2026-03-04", claimed_handle="@jane_roe")
        self.assertEqual(res["check"]["status"], "PASS", res["check"]["hints"])
        self.assertEqual(res["platform"]["key"], "x")
        self.assertEqual([h for h in res["check"]["hints"] if h["confidence"] >= SH.WEAK_FROM], [])

    def test_the_name_rules_of_the_platform(self):
        res = self.check(lines=["@this_name_is_far_too_long_for_x"], claimed_url="https://x.com/a")
        self.assertIn("handle_syntax", self.kinds(res))
        self.assertEqual(res["check"]["status"], "PARTIAL")
        ok = self.check(lines=["@jane.roe"], claimed_url="https://www.instagram.com/p/x")
        self.assertNotIn("handle_syntax", self.kinds(ok))
        bad = self.check(lines=["@jane..roe"], claimed_url="https://www.instagram.com/p/x")
        self.assertIn("handle_syntax", self.kinds(bad))

    def test_a_handle_that_differs_from_the_claimed_one(self):
        res = self.check(lines=["@someone_else", "text"], claimed_handle="jane_roe", claimed_url="https://x.com/a")
        self.assertIn("handle_mismatch", self.kinds(res))
        self.assertEqual(res["check"]["status"], "FAIL")

    def test_lookalike_characters_and_digit_swaps_of_the_claimed_handle(self):
        shown = "@jane_r" + A_CYR + "e"                                   # a Cyrillic a in the place of a Latin one
        res = self.check(lines=[shown], claimed_handle="jane_rae", claimed_url="https://x.com/a")
        self.assertIn("handle_lookalike_of_claimed", self.kinds(res))
        self.assertIn("handle_mixed_script", self.kinds(res))
        self.assertEqual(res["check"]["status"], "FAIL")
        self.assertIn("handle_lookalike_of_claimed", self.kinds(self.check(lines=["@jane_r0e"], claimed_handle="jane_roe", claimed_url="https://x.com/a")))
        self.assertIn("handle_lookalike_of_claimed", self.kinds(self.check(lines=["@rnaria"], claimed_handle="maria", claimed_url="https://x.com/a")))
        self.assertNotIn("handle_lookalike_of_claimed", self.kinds(self.check(lines=["@jane_roe"], claimed_handle="jane_roe", claimed_url="https://x.com/a")))

    def test_an_invisible_character_in_a_name_is_reported_without_printing_it(self):
        res = self.check(lines=["@jane" + ZWSP + "_roe"], claimed_url="https://x.com/a")
        self.assertIn("invisible_in_name", self.kinds(res))
        text = json.dumps(res, ensure_ascii=True)
        self.assertNotIn("\\u200b", text)
        self.assertIn("<U+200B>", text)

    def test_a_verification_mark_written_into_the_name(self):
        res = self.check(lines=["Jane Roe " + CHECK, "@jane_roe"], claimed_url="https://x.com/a")
        self.assertIn("verification_mark_in_name", self.kinds(res))
        self.assertIn("verification_mark_in_name", self.kinds(self.check(lines=["Official Jane Roe", "@jane_roe"], claimed_url="https://x.com/a")))

    def test_dates_that_cannot_be_right(self):
        future = self.check(lines=["@a_b", "9:00 AM Jan 5, 2027"], claimed_url="https://x.com/a")
        self.assertIn("date_in_future", self.kinds(future))
        old = self.check(lines=["@a_b", "9:00 AM Mar 4, 2005"], claimed_url="https://x.com/a")
        self.assertIn("date_before_platform", self.kinds(old))
        self.assertIn("date_before_platform", self.kinds(self.check(lines=["@a_b", "4 Mar 2019"], claimed_url="https://www.threads.net/@a")))
        self.assertNotIn("date_in_future", self.kinds(self.check(lines=["Dec 11, 2026"], claimed_url="https://x.com/a")))   # today is not the future

    def test_the_date_in_the_image_against_the_claimed_date(self):
        res = self.check(claimed_date="2026-04-01", claimed_url="https://x.com/a")
        self.assertIn("date_mismatch", self.kinds(res))
        same = self.check(claimed_date="2026-03-04", claimed_url="https://x.com/a")
        self.assertNotIn("date_mismatch", self.kinds(same))
        self.assertEqual([d for d in SH.parse_dates(["on 04.03.2026 and 2026-03-04 and 31 Feb 2026"]) if d[0]][:2][0][0], "2026-03-04")
        self.assertEqual([d[0] for d in SH.parse_dates(["31 Feb 2026"])], [""])

    def test_a_weak_date_form_is_only_listed(self):
        res = self.check(lines=["@a_b", "04.03.2026"], claimed_url="https://x.com/a")
        weak = [h for h in res["check"]["hints"] if h["kind"] == "date_format"]
        self.assertTrue(weak and weak[0]["confidence"] < SH.WEAK_FROM)
        self.assertEqual(res["check"]["status"], "PASS")

    def test_counters_that_cannot_be_true(self):
        res = self.check(lines=["@a_b", "900 views", "12K likes"], claimed_url="https://x.com/a")
        self.assertIn("counter_exceeds_views", self.kinds(res))
        self.assertIn("counter_impossible", self.kinds(self.check(lines=["@a_b", "9B followers"], claimed_url="https://x.com/a")))
        self.assertEqual(SH.counters(["1.2K views", "3,400 likes", "2 M reposts"]), {"view": 1200.0, "like": 3400.0, "repost": 2000000.0})
        self.assertEqual(SH.counters(["1,5K likes", "12 345 views"]), {"like": 1500.0, "view": 12345.0})
        self.assertNotIn("counter_exceeds_views", self.kinds(self.check(lines=["@a_b", "5K views", "12 likes"], claimed_url="https://x.com/a")))

    def test_software_tags_in_the_metadata(self):
        self.assertIn("editor_tag", self.kinds(self.check(self.png(text={"Software": "Adobe Photoshop 25.0"}))))
        self.assertIn("generator_tag", self.kinds(self.check(self.png(text={"Software": "Fake Post Generator 2"}))))
        self.assertIn("ai_generation_tag", self.kinds(self.check(self.png(text={"Software": "Midjourney v9"}))))
        ai = self.check(self.png(text={"parameters": "a photo of a post\nSteps: 30, Sampler: Euler"}))
        self.assertIn("ai_generation_tag", self.kinds(ai))
        self.assertEqual(ai["check"]["status"], "FAIL")
        tag = self.check(self.png(text={"Software": "Android 15 screenshot tool"}))
        self.assertEqual(self.kinds(tag) - {"render_size"}, set())
        self.assertTrue(any("capture" in n for n in tag["notes"]))

    def test_a_canvas_word_is_not_an_editor(self):
        self.assertNotIn("editor_tag", self.kinds(self.check(self.png(text={"Software": "Canvas renderer"}))))

    def test_the_file_older_than_the_post_it_shows(self):
        old = self.png(exif=FX.tiff({}, {0x9003: "2026:01:10 10:00:00"}))
        res = self.check(old, claimed_date="2026-03-04")
        self.assertIn("file_older_than_post", self.kinds(res))
        newer = self.png(exif=FX.tiff({}, {0x9003: "2026:03:05 10:00:00"}))
        self.assertNotIn("file_older_than_post", self.kinds(self.check(newer, claimed_date="2026-03-04")))
        future = self.png(exif=FX.tiff({}, {0x9003: "2027:03:05 10:00:00"}))
        self.assertIn("file_date_in_future", self.kinds(self.check(future)))

    def test_weak_rendering_notes_never_change_the_status(self):
        res = self.check(self.file("a.jpg", FX.jpeg_header(1000, 777)), claimed_url="https://x.com/a")
        weak = {h["kind"] for h in res["check"]["hints"] if h["confidence"] < SH.WEAK_FROM}
        self.assertEqual(weak, {"render_jpeg", "render_size"})
        self.assertEqual(res["check"]["status"], "PASS")
        std = self.check(self.png())
        self.assertNotIn("render_size", self.kinds(std))
        small = self.check(self.file("s.png", FX.png(FX.mock_post(540, 960))))
        self.assertIn("render_size", self.kinds(small))

    def test_hints_are_sorted_strongest_first_and_have_the_family_fields(self):
        res = self.check(lines=["@x_y", "9:00 AM Jan 5, 2027", "900 views", "12K likes"], claimed_url="https://x.com/a")
        conf = [h["confidence"] for h in res["check"]["hints"]]
        self.assertEqual(conf, sorted(conf, reverse=True))
        for h in res["check"]["hints"]:
            self.assertEqual(set(h) - {"excerpt"}, {"kind", "confidence", "note"})
            self.assertTrue(0 <= h["confidence"] <= 1)


class StatusAndText(Base):
    def test_no_text_gives_a_partial_result_that_says_so(self):
        res = SH.analyze(self.png(text={"Software": "Android"}), ocr_text="", use_ocr=False, today=TODAY)
        self.assertEqual(res["check"]["status"], "PARTIAL")
        self.assertIn("text not read", res["check"]["note"])
        self.assertTrue(any("no text" in n for n in res["notes"]))

    def test_nothing_to_check_is_not_run(self):
        res = SH.analyze(self.png(), ocr_text="", use_ocr=False, today=TODAY)
        self.assertEqual([h for h in res["check"]["hints"] if h["confidence"] >= SH.WEAK_FROM], [])
        self.assertEqual(res["check"]["status"], "NOT_RUN")

    def test_the_platform_comes_from_the_text_when_no_address_is_given(self):
        res = self.check(lines=["Jane Roe", "@jane_roe", "instagram.com/p/abc"])
        self.assertEqual((res["platform"]["key"], res["platform"]["from"]), ("instagram", "an address shown in the image text"))
        none = self.check(lines=["@jane_roe", "some text"])
        self.assertIsNone(none["platform"]["key"])
        self.assertTrue(any("platform could not be told" in n for n in none["notes"]))

    def test_bad_arguments_are_refused(self):
        for kw in ({"claimed_url": "ftp://x.test/a"}, {"claimed_url": "https://u:p" + chr(64) + "x.test/a"}, {"claimed_date": "March"}, {"claimed_handle": "a b"},
                   {"claimed_handle": "a,b"}, {"claimed_handle": "a/b"}):
            with self.assertRaises(SH.ScreenshotError, msg=kw):
                SH.analyze(self.png(), ocr_text="x", use_ocr=False, **kw)

    def test_text_lines_are_cleaned_and_bounded(self):
        lines = SH.lines_from_text("a\r\nb\x07c\n\n" + "z" * 1000)
        self.assertEqual(lines[0], "a")
        self.assertEqual(lines[1], "bc")
        self.assertEqual(len(lines[2]), SH.MAX_LINE_CHARS)
        self.assertEqual(len(SH.lines_from_text("x\n" * 5000)), SH.MAX_TEXT_LINES)
        worker = {"frames": {"kf_0001.jpg": [{"text": "Jane", "box": [], "score": 0.9}, {"text": "@jane", "box": [], "score": 0.9}]}}
        self.assertEqual(SH.lines_from_ocr_result(worker), ["Jane", "@jane"])
        self.assertEqual(SH.lines_from_ocr_result({"lines": ["a", {"text": "b"}]}), ["a", "b"])


class OcrProcess(Base):
    def test_the_worker_runs_in_a_child_process_on_a_copy_and_its_text_is_used(self):
        import fnbf_media
        calls = []

        def fake_run(argv, timeout=300, cwd=None):
            calls.append(argv)
            Path(argv[4]).write_text(json.dumps({"frames": {"kf_0001.jpg": [{"text": "@jane_roe", "box": [], "score": 0.9}]}}), encoding="utf-8")
            self.assertTrue((Path(argv[5]) / "kf_0001.jpg").is_file())     # the copy exists while the child runs
            return {"ok": True, "code": 0, "out": "", "err": ""}
        real = fnbf_media.tool_paths
        fnbf_media.tool_paths = lambda cfg=None, env=None, **kw: {"rapidocr": {"found": True}}
        self.addCleanup(setattr, fnbf_media, "tool_paths", real)
        shot = self.png()
        res = SH.analyze(shot, runner=fake_run, today=TODAY, claimed_url="https://x.com/a")
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0][3], res["text"]["source"], res["text"]["lines"]), ("ocr", "the OCR child process", 1))
        self.assertFalse((Path(calls[0][5]) / "kf_0001.jpg").exists(), "the temporary copy is removed")
        self.assertTrue(shot.exists())

    def test_without_rapidocr_nothing_is_started_and_the_note_says_how_to_continue(self):
        import fnbf_media
        real = fnbf_media.tool_paths
        fnbf_media.tool_paths = lambda cfg=None, env=None, **kw: {"rapidocr": {"found": False}}
        self.addCleanup(setattr, fnbf_media, "tool_paths", real)

        def never(*a, **k):
            raise AssertionError("no child process without the OCR package")
        res = SH.analyze(self.png(), runner=never, today=TODAY)
        self.assertEqual(res["text"]["lines"], 0)
        self.assertTrue(any("--ocr-text" in n for n in res["notes"]))

    def test_a_failed_ocr_is_reported_not_taken_for_no_text(self):
        import fnbf_media
        real = fnbf_media.tool_paths
        fnbf_media.tool_paths = lambda cfg=None, env=None, **kw: {"rapidocr": {"found": True}}
        self.addCleanup(setattr, fnbf_media, "tool_paths", real)
        res = SH.analyze(self.png(), runner=lambda argv, timeout=0, cwd=None: {"ok": False, "code": 1, "out": "", "err": "engine error"}, today=TODAY)
        self.assertTrue(any("OCR failed" in n for n in res["notes"]))


class ReverseImagePlan(Base):
    def test_the_plan_is_manual_and_sends_nothing(self):
        res = self.check(claimed_url="https://x.com/jane_roe/status/1", claimed_handle="jane_roe")
        plan = res["check"]["reverse_image_plan"]
        self.assertTrue(plan["manual"])
        self.assertIn("uploads nothing", plan["note"])
        self.assertEqual(set(plan["upload_at"]), {"TinEye", "Google Lens", "Bing Visual Search", "Yandex Images"})
        self.assertEqual(plan["image_sha256"], res["check"]["image"]["sha256"])
        urls = [o["url"] for o in plan["originals"]]
        self.assertIn("https://x.com/jane_roe/status/1", urls)
        self.assertIn("https://x.com/jane_roe", urls)
        self.assertTrue(any(q.startswith('"The council will vote') for q in plan["text_queries"]))

    def test_no_profile_link_for_a_name_the_platform_does_not_allow(self):
        res = self.check(lines=["@jane_roe", "x"], claimed_handle="not a valid/name", claimed_url="https://x.com/a") if False else \
            self.check(lines=["@this_name_is_far_too_long_for_x"], claimed_url="https://x.com/a")
        self.assertFalse(any("this_name" in o["url"] for o in res["check"]["reverse_image_plan"]["originals"]))


class Command(Base):
    def test_text_and_json_output(self):
        shot = self.png()
        code, out, err = run("screenshot", str(shot), "--ocr-text", "\n".join(CLEAN_LINES), "--claimed-url", "https://x.com/a", "--claimed-date", "2026-03-04")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("screenshot check: PASS", out)
        self.assertIn("reverse-image and text search (manual; nothing was sent)", out)
        code, out, _ = run("screenshot", str(shot), "--ocr-text", "@a_b", "--json", "--claimed-url", "https://x.com/a")
        self.assertEqual(json.loads(out)["schema"], "fnbf.screenshot/1")

    def test_the_ocr_fixture_file(self):
        shot, fx = self.png(), self.file("ocr.json", json.dumps({"lines": CLEAN_LINES}).encode())
        code, out, _ = run("screenshot", str(shot), "--ocr-json", str(fx), "--claimed-url", "https://x.com/a")
        self.assertEqual(code, 0)
        self.assertIn("7 line(s) from a stored OCR result", out)
        code, _, err = run("screenshot", str(shot), "--ocr-json", str(fx), "--ocr-text", "x")
        self.assertEqual((code, err.startswith("error: ")), (2, True))

    def test_errors_exit_2(self):
        for argv in (["screenshot", str(self.dir / "no.png")], ["screenshot", str(self.file("t.png", b"text"))],
                     ["screenshot", str(self.png()), "--claimed-date", "soon"], ["screenshot", str(self.png()), "--report", "r.json"]):
            code, _, err = run(*argv, "--no-ocr")
            self.assertEqual(code, 2, argv)
            self.assertTrue(err.startswith("error: "), argv)

    def test_the_check_is_stored_in_a_claim_and_the_report_stays_valid(self):
        rep = sample()
        path = self.file("report.json", json.dumps(rep).encode())
        before = fnbf_render.level(rep)["level"]
        code, _, err = run("screenshot", str(self.png()), "--ocr-text", "@jane_roe\n9:00 AM Jan 5, 2027", "--claimed-url", "https://x.com/a", "--report", str(path), "--claim", "C4")
        self.assertEqual(code, 0, err)
        stored = json.loads(path.read_text(encoding="utf-8"))
        shot = claim(stored, "C4")["checks"]["screenshot"]
        self.assertEqual(shot["status"], "FAIL")
        self.assertTrue(any(h["kind"] == "date_in_future" for h in shot["hints"]))
        self.assertIn("reverse_image_plan", shot)
        self.assertEqual(S.validate(stored), [])
        self.assertEqual(fnbf_render.level(stored)["level"], before, "hints add nothing to the level")
        self.assertTrue((self.dir / "report.md").is_file())
        sig = [s["kind"] for s in S.family_block(stored, "0.4.0")["signals"]]
        self.assertIn("SCREENSHOT_DATE_IN_FUTURE", sig)

    def test_an_unknown_claim_is_refused(self):
        path = self.file("report.json", json.dumps(sample()).encode())
        code, _, err = run("screenshot", str(self.png()), "--no-ocr", "--report", str(path), "--claim", "C99")
        self.assertEqual(code, 2)
        self.assertIn("C99", err)

    def test_the_image_is_never_modified(self):
        shot = self.png()
        before = shot.read_bytes()
        run("screenshot", str(shot), "--ocr-text", "x")
        self.assertEqual(shot.read_bytes(), before)


class McpTool(Base):
    def b64(self, path=None):
        return base64.b64encode((path or self.png()).read_bytes()).decode()

    def test_the_tool_takes_the_image_as_data_and_never_a_path(self):
        schema = next(t[3] for t in fnbf_mcp.TOOLS if t[0] == "check_screenshot")
        self.assertEqual(set(schema["properties"]), {"image_base64", "claimed_url", "claimed_date", "claimed_handle", "ocr_text"})
        self.assertEqual(schema["required"], ["image_base64"])

    def test_a_result_with_the_given_text(self):
        res = fnbf_mcp.check_screenshot(self.b64(), claimed_url="https://x.com/a", ocr_text="@a_b\n9:00 AM Jan 5, 2027")["result"]
        self.assertEqual(res["check"]["status"], "FAIL")
        self.assertEqual(res["text"]["source"], "the --ocr-text given")

    def test_the_ocr_process_is_not_started_from_the_server(self):
        res = fnbf_mcp.check_screenshot(self.b64())["result"]
        self.assertEqual(res["text"]["source"], "none")

    def test_errors_are_results_not_crashes(self):
        for kw in ({"image_base64": ""}, {"image_base64": "!!!not base64!!!"}, {"image_base64": base64.b64encode(b"text").decode()},
                   {"image_base64": "A" * (fnbf_mcp.MAX_IMAGE_B64 + 1)}, {"image_base64": self.b64(), "claimed_date": "x"}):
            out = fnbf_mcp.check_screenshot(**kw)
            self.assertIn("error", out, str(kw)[:60])
        self.assertNotIn("image.bin", fnbf_mcp.check_screenshot(base64.b64encode(b"text").decode())["error"])

    def test_the_temporary_file_is_gone_after_the_call(self):
        import tempfile as tf
        seen = []
        real = tf.TemporaryDirectory

        class Spy(real):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(Path(self.name))
        tf.TemporaryDirectory = Spy
        self.addCleanup(setattr, tf, "TemporaryDirectory", real)
        fnbf_mcp.check_screenshot(self.b64())
        self.assertTrue(seen and not any(p.exists() for p in seen))


class Rendering(Base):
    def test_the_hints_and_the_spread_are_shown_in_both_languages_and_inert(self):
        rep = sample()
        c = claim(rep, "C4")
        c["checks"]["screenshot"] = {"status": "FAIL", "note": "n", "hints": [{"kind": "date_in_future", "confidence": 0.7, "note": "a <b>tag</b> and [a link](http://x.test)"}]}
        c["checks"]["spread"] = {"status": "PARTIAL", "note": "low sample", "band": "MIXED"}
        for lang, head in (("en", "Screenshot hints (aids for a human, not findings):"), ("pl", "Wskazówki ze zrzutu ekranu (pomoc dla człowieka, nie ustalenia):")):
            md = fnbf_render.render_markdown(rep, lang)
            self.assertIn(head, md)
            self.assertIn("date_in_future (0.7)", md)
            self.assertNotIn("<b>", md)
            self.assertNotIn("](http", md)
        self.assertIn("Spread (context only, 0 points): MIXED (low sample)", fnbf_render.render_markdown(rep, "en"))

    def test_a_report_without_them_renders_as_before(self):
        md = fnbf_render.render_markdown(sample(), "en")
        self.assertNotIn("Screenshot hints", md)
        self.assertNotIn("Spread (context only", md)


class Drawn(unittest.TestCase):
    def test_the_fixture_script_writes_the_files(self):
        with tempfile.TemporaryDirectory() as d:
            names = FX.write_all(Path(d))
            self.assertEqual(names, ["post-edited.png", "post-small.png", "post.gif", "post.jpg", "post.png", "post.webp"])
            self.assertEqual(SH.read_image(Path(d) / "post.jpg")["exif"]["Software"], "Photoshop")
            self.assertEqual(SH.read_image(Path(d) / "post-edited.png")["text"]["Software"], "Adobe Photoshop 25.0")


if __name__ == "__main__":
    unittest.main()
