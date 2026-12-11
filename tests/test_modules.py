"""The FNBF wiring of the shared modules trend, guru and deepfake: commands, MCP tools, bounded input, checks.spread, claim drafts, host tools.

The module logic itself is tested by the copied tests (tests/test_trend.py, test_guru*.py, test_deepfake.py). Everything here is offline (sockets blocked), with fictional
handles, example.com and .test links; the screenshot is drawn by a script. unittest and pytest.
"""
import contextlib
import copy
import datetime as dt
import io
import json
import random
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, claim, sample

import fnbf
import fnbf_media
import fnbf_mcp
import fnbf_modules as M
import fnbf_render
import fnbf_schema as S
import screenshot_fixtures as SF

BASE = dt.datetime(2026, 12, 1, 8, 0, tzinfo=dt.timezone.utc)
VOCAB = ("amber basalt cobalt dune ember fjord glacier harbor island juniper kelp lagoon meadow nectar orchid prairie quartz reef summit tundra "
         "umber valley willow yarrow zephyr almond bramble clover dahlia elder fennel ginger hazel indigo jasmine kestrel lavender maple nutmeg "
         "olive pepper quince rowan sage thistle violet walnut yew zinnia aspen birch cedar dogwood elm fir gorse holly ivy larch moss oak pine").split()
SALES = ("Join the Fictional Wealth Academy. Make $10,000 a month with AI in 30 days, guaranteed. Only 3 spots left, offer ends tonight! "
         "Buy now at https://pay.example.com/checkout and see https://course.example.com/offer")


def iso(minutes):
    return (BASE + dt.timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def pushed(n=40):
    return [{"id": str(i), "platform": "x", "handle": f"newsfan{48210 + i}", "time": iso(i % 8),
             "text": "BREAKING the Northbridge dam failed right now, share before they delete this https://dam-alert.example.com/n?x=" + str(i),
             "account_age_days": 3} for i in range(n)]


def organic(n=40):
    rng = random.Random(3)
    return [{"id": str(i), "platform": "x", "handle": f"{rng.choice(VOCAB)}_{rng.choice(VOCAB)}{i % 7}", "time": iso(i * 137 + (i % 5) * 11),
             "text": " ".join(rng.sample(VOCAB, 9)) + f" number {i}", "links": [f"https://news{i}.test/story/{i}"], "account_age_days": 400 + i * 7}
            for i in range(n)]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fnbf.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        def refuse(*a, **k):
            raise AssertionError("the modules must not open a socket")
        for name in ("connect", "connect_ex"):
            real = getattr(socket.socket, name)
            setattr(socket.socket, name, refuse)
            self.addCleanup(setattr, socket.socket, name, real)
        p = mock.patch.object(socket, "getaddrinfo", refuse)
        p.start()
        self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def put(self, name, data):
        p = self.dir / name
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return p

    def report(self, name="report.json"):
        return self.put(name, sample())


# --------------------------------------------------------------------------- trend

class Trend(Base):
    def test_a_pushed_wave_is_pushed_likely_and_stored_as_a_fail_check(self):
        res = M.run_module("trend", M.trend_inputs(pushed())[0])
        self.assertEqual((res["status"], res["data"]["label"]), ("OK", "PUSHED_LIKELY"))
        chk = M.spread_check(res)
        self.assertEqual((chk["status"], chk["band"]), ("FAIL", "PUSHED_LIKELY"))
        self.assertEqual(chk["sample"]["posts"], 40)
        self.assertIn("0 points", chk["note"])
        self.assertTrue(all(s["id"] and s["evidence"] for s in chk["signals"]))

    def test_an_organic_wave_passes(self):
        res = M.run_module("trend", M.trend_inputs(organic())[0])
        chk = M.spread_check(res)
        self.assertEqual((res["data"]["label"], chk["status"], chk["signals"]), ("ORGANIC_LIKELY", "PASS", []))

    def test_a_small_sample_is_partial_and_says_so(self):
        res = M.run_module("trend", M.trend_inputs(pushed(12))[0])
        self.assertTrue(res["data"]["sample"]["low_sample"])
        self.assertNotEqual(res["data"]["label"], "PUSHED_LIKELY")      # the label is at most MIXED below 30 posts
        chk = M.spread_check(res)
        self.assertEqual(chk["status"], "PARTIAL")
        self.assertIn("low sample", chk["note"])
        self.assertTrue(any("LOW SAMPLE" in x for x in res["limits"]))

    def test_too_few_posts_is_no_input_and_not_run(self):
        res = M.run_module("trend", M.trend_inputs(pushed(1))[0])
        self.assertEqual(res["status"], "NO_INPUT")
        self.assertEqual(M.spread_check(res)["status"], "NOT_RUN")

    def test_the_same_input_gives_the_same_answer(self):
        a = M.run_module("trend", M.trend_inputs(pushed())[0])
        b = M.run_module("trend", M.trend_inputs(copy.deepcopy(pushed()))[0])
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_input_is_bounded_and_typed(self):
        with self.assertRaises(M.ModuleInputError):
            M.trend_inputs(pushed(M.MAX_POSTS + 1))
        with self.assertRaises(M.ModuleInputError):
            M.trend_inputs({"posts": "nope"})
        with self.assertRaises(M.ModuleInputError):
            M.trend_inputs(["a", "b"])
        long = pushed(3)
        long[0]["text"] = "x" * 5000
        long[1]["links"] = ["https://a.example.com/%d" % i for i in range(100)]
        long[2]["nested"] = {"a": 1}
        out, notes = M.trend_inputs(long)
        self.assertEqual(len(out["posts"][0]["text"]), M.MAX_POST_TEXT)
        self.assertEqual(len(out["posts"][1]["links"]), M.MAX_LINKS)
        self.assertNotIn("nested", out["posts"][2])
        self.assertTrue(any("cut to" in n for n in notes))

    def test_the_command_stores_the_check_and_the_level_does_not_move(self):
        path = self.report()
        before = fnbf_render.level(json.loads(path.read_text(encoding="utf-8")))["level"]
        self.assertEqual(before, 824)
        posts = self.put("posts.json", pushed())
        code, out, err = run("trend", "--posts", str(posts), "--report", str(path), "--claim", "C1")
        self.assertEqual(code, 0, err)
        rep = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(S.validate(rep), [])
        spread = claim(rep, "C1")["checks"]["spread"]
        self.assertEqual((spread["status"], spread["band"]), ("FAIL", "PUSHED_LIKELY"))
        self.assertEqual(fnbf_render.level(rep)["level"], before)        # context: 0 points
        md = fnbf_render.render_markdown(rep, "en")
        self.assertIn("Spread (context only, 0 points): PUSHED_LIKELY", md)
        self.assertIn("Rozprzestrzenianie (tylko kontekst, 0 pkt): PUSHED_LIKELY", fnbf_render.render_markdown(rep, "pl"))

    def test_the_text_output_prints_the_band_the_confidence_and_the_sample(self):
        for posts, band in ((pushed(), "PUSHED_LIKELY"), (organic(), "ORGANIC_LIKELY")):
            code, out, err = run("trend", "--posts", str(self.put("posts.json", posts)))
            self.assertEqual(code, 0, err)
            lines = out.splitlines()
            self.assertEqual(lines[0], "module trend: OK")
            self.assertTrue(lines[1].startswith(f"  answer: {band} (confidence "), lines[1])
            self.assertIn("sample of 40 posts from 40 accounts", lines[1])
            self.assertNotIn("LOW SAMPLE", lines[1])
        want = M.run_module("trend", M.trend_inputs(pushed())[0])["data"]["pushed_confidence"]
        code, out, _ = run("trend", "--posts", str(self.put("posts.json", pushed())))
        self.assertIn(f"(confidence {want:.3f})", out)

    def test_the_text_output_of_a_small_sample_says_low_sample_and_is_at_most_mixed(self):
        code, out, err = run("trend", "--posts", str(self.put("posts.json", pushed(12))))
        self.assertEqual(code, 0, err)
        answer = out.splitlines()[1]
        self.assertIn("sample of 12 posts", answer)
        self.assertIn("LOW SAMPLE", answer)
        self.assertNotIn("PUSHED_LIKELY", answer)

    def test_the_json_output_and_a_run_with_no_answer_are_not_changed(self):
        code, out, _ = run("trend", "--posts", str(self.put("posts.json", pushed())), "--json")
        self.assertEqual(json.loads(out)["data"]["label"], "PUSHED_LIKELY")
        self.assertNotIn("answer:", out)
        code, out, _ = run("trend", "--posts", str(self.put("one.json", pushed(1))))
        self.assertNotIn("answer:", out)

    def test_the_command_needs_a_claim_and_a_real_file(self):
        posts = self.put("posts.json", pushed())
        code, _, err = run("trend", "--posts", str(posts), "--report", str(self.report()))
        self.assertEqual(code, 2)
        self.assertIn("--claim", err)
        code, _, err = run("trend", "--posts", str(self.dir / "missing.json"))
        self.assertEqual(code, 2)
        self.assertIn("not a regular file", err)
        bad = self.dir / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        code, _, err = run("trend", "--posts", str(bad))
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", err)

    def test_a_claim_that_does_not_exist_is_refused_and_the_report_stays_as_it_was(self):
        path = self.report()
        raw = path.read_bytes()
        code, _, err = run("trend", "--posts", str(self.put("posts.json", pushed())), "--report", str(path), "--claim", "C99")
        self.assertEqual(code, 2)
        self.assertIn("no claim", err)
        self.assertEqual(path.read_bytes(), raw)

    def test_the_family_block_shows_the_spread_as_context_with_no_confidence_of_its_own(self):
        rep = sample()
        claim(rep, "C1")["checks"]["spread"] = M.spread_check(M.run_module("trend", M.trend_inputs(pushed())[0]))
        self.assertEqual(S.validate(rep), [])
        block = S.family_block(rep)
        kinds = [s["kind"] for s in block["signals"]]
        self.assertIn("SPREAD_PUSHED_LIKELY", kinds)
        band = next(s for s in block["signals"] if s["kind"] == "SPREAD_PUSHED_LIKELY")
        self.assertIsNone(band["confidence"])
        self.assertIn("0 points", band["note"])
        self.assertEqual(block["level"], 824)

    def test_the_mcp_tool_returns_the_result_and_the_spread_check(self):
        out = fnbf_mcp.analyze_trend(pushed())
        self.assertEqual(out["result"]["data"]["label"], "PUSHED_LIKELY")
        self.assertEqual(out["spread_check"]["band"], "PUSHED_LIKELY")
        self.assertIn("error", fnbf_mcp.analyze_trend([1, 2, 3]))
        self.assertIn("error", fnbf_mcp.analyze_trend(pushed(M.MAX_POSTS + 1)))


# --------------------------------------------------------------------------- guru

class Guru(Base):
    def test_the_sales_text_gives_evidence_leads_and_claim_drafts(self):
        inputs, _ = M.guru_inputs({"text": SALES})
        res = M.run_module("guru", inputs)
        self.assertEqual(res["status"], "OK")
        kinds = {s["kind"] for s in res["signals"]}
        self.assertIn("MONEY_INCOME_CLAIM", kinds)
        self.assertTrue(all(0 < s["confidence"] <= 1 for s in res["signals"]))
        self.assertTrue(res["leads"] and all(ld["manual"] for ld in res["leads"]))
        self.assertTrue(res["data"]["claim_drafts"])
        self.assertTrue(any("not a verdict" in x for x in res["limits"]))

    def test_plain_news_text_gives_no_income_signal(self):
        res = M.run_module("guru", M.guru_inputs({"text": "The council met on Tuesday and approved the budget for the new library. The vote was nine to two."})[0])
        self.assertFalse([s for s in res["signals"] if s["kind"].startswith("MONEY_")])

    def test_nothing_to_read_is_no_input(self):
        res = M.run_module("guru", {})
        self.assertEqual(res["status"], "NO_INPUT")

    def test_the_drafts_become_unchecked_claims_without_touching_the_level(self):
        rep = sample()
        before = fnbf_render.level(rep)["level"]
        res = M.run_module("guru", M.guru_inputs({"text": SALES})[0])
        added = M.claims_from_guru(res, rep)
        self.assertTrue(added)
        self.assertTrue(all(c["verdict"] == "UNCHECKED" and c["id"].startswith("G") for c in added))
        self.assertEqual(S.validate(rep), [])
        self.assertEqual(fnbf_render.level(rep)["level"], before)
        self.assertEqual(len({c["id"] for c in rep["claims"]}), len(rep["claims"]))
        self.assertTrue(any("guru module" in x for x in rep["limitations"]))
        again = M.claims_from_guru(res, rep)        # the same promises are not added twice
        self.assertEqual(again, [])

    def test_guru_signals_are_not_part_of_the_family_block_or_the_report(self):
        rep = sample()
        res = M.run_module("guru", M.guru_inputs({"text": SALES})[0])
        M.claims_from_guru(res, rep)
        text = json.dumps(S.family_block(rep)) + json.dumps(rep)
        self.assertNotIn("MONEY_INCOME_CLAIM", text)
        self.assertNotIn("SELLS_THE_DREAM", text)

    def test_the_command_writes_claims_into_a_new_valid_report(self):
        page = self.dir / "page.txt"
        page.write_text(SALES, encoding="utf-8")
        out_report = self.dir / "new-report.json"
        code, out, err = run("guru", "--text-file", str(page), "--to-report", str(out_report), "--title", "Fictional academy", "--url", "https://course.example.com/offer")
        self.assertEqual(code, 0, err)
        rep = json.loads(out_report.read_text(encoding="utf-8"))
        self.assertEqual(S.validate(rep), [])
        self.assertTrue(rep["claims"] and rep["claims"][0]["id"] == "G1")
        self.assertEqual(rep["subject"]["url"], "https://course.example.com/offer")
        self.assertIn("MONEY_INCOME_CLAIM", out)
        n = len(rep["claims"])
        code, _, _ = run("guru", "--text-file", str(page), "--to-report", str(out_report))
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out_report.read_text(encoding="utf-8"))["claims"]), n)

    def test_the_block_list_formats_are_the_gbf_ones(self):
        page = self.dir / "page.txt"
        page.write_text(SALES + " Follow https://www.instagram.com/fictional_coach", encoding="utf-8")
        code, out, _ = run("guru", "--text-file", str(page), "--blocklist-format", "domains")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["# GBF local block list: one domain per line", "course.example.com", "pay.example.com"])
        code, out, _ = run("guru", "--text-file", str(page), "--blocklist-format", "ublock")
        self.assertEqual(out.splitlines(), ["! GBF local block list (uBlock filters); import it yourself", "||course.example.com^", "||pay.example.com^"])
        code, out, _ = run("guru", "--text-file", str(page), "--blocklist-format", "txt")
        self.assertTrue(out.startswith("# GBF local block list: evidence in the report; nothing was reported or blocked on any platform"))
        self.assertNotIn("instagram", out)         # platforms are never on the list

    def test_a_block_list_needs_something_to_read(self):
        code, out, err = run("guru", "--inputs", str(self.put("empty.json", {})), "--blocklist-format", "domains")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no block list", err)

    def test_an_income_screenshot_goes_through_the_command_with_supplied_text(self):
        shot = self.dir / "proof.png"
        shot.write_bytes(SF.png(SF.mock_post(540, 960)))
        text = "Starting balance 1000\nNet profit 500\nBalance 2000\nAccount ID 4821\nDate 2026-11-30"
        code, out, err = run("guru", "--screenshot", str(shot), "--ocr-text", text, "--json")
        self.assertEqual(code, 0, err)
        res = json.loads(out)
        self.assertIn("SHOT_ARITHMETIC_MISMATCH", {s["kind"] for s in res["signals"]})
        self.assertEqual(res["data"]["screenshots"][0]["status"], "OK")

    def test_mcp_never_takes_a_path_and_drops_the_keys_that_name_a_file(self):
        schema = next(t[3] for t in fnbf_mcp.TOOLS if t[0] == "analyze_guru")
        self.assertFalse({"path", "file", "folder", "dir", "base_dir", "screenshots", "photo"} & set(schema["properties"]))
        out = fnbf_mcp.analyze_guru(text=SALES, testimonials=[{"id": "t1", "name": "Fictional Customer", "text": "Great!", "photo": "photo-that-must-not-be-read.png"}])
        self.assertEqual(out["result"]["status"], "OK")
        self.assertNotIn("photo", json.dumps(out["result"]["data"].get("testimonials", {})))
        inputs, _ = M.guru_inputs({"text": "x", "testimonials": [{"id": "t", "photo": "a.png"}], "screenshots": [{"file": "b.png"}], "base_dir": "."})
        self.assertNotIn("screenshots", inputs)
        self.assertNotIn("base_dir", inputs)
        self.assertNotIn("photo", inputs["testimonials"][0])
        kept, _ = M.guru_inputs({"text": "x", "testimonials": [{"id": "t", "photo": "a.png"}], "screenshots": [{"file": "b.png"}]}, allow_paths=True)
        self.assertEqual(kept["screenshots"][0]["file"], "b.png")

    def test_guru_input_is_bounded(self):
        with self.assertRaises(M.ModuleInputError):
            M.guru_inputs("a string")
        with self.assertRaises(M.ModuleInputError):
            M.guru_inputs({"pages": "not a list"})
        out, notes = M.guru_inputs({"text": "x" * (M.MAX_TEXT + 10), "links": ["https://a.example.com"] * (M.MAX_ITEMS + 5)})
        self.assertEqual(len(out["text"]), M.MAX_TEXT)
        self.assertEqual(len(out["links"]), M.MAX_ITEMS)
        self.assertTrue(any("cut to" in n for n in notes) and any("first" in n for n in notes))


# --------------------------------------------------------------------------- deepfake (skeleton)

class Deepfake(Base):
    def test_the_skeleton_says_skipped_and_why(self):
        res = M.run_module("deepfake", {"provenance": None}, {"release": fnbf.__version__})
        self.assertEqual((res["status"], res["signals"]), ("SKIPPED", []))
        self.assertEqual(res["data"]["reason"], "not implemented in 0.4.0")
        self.assertFalse(res["data"]["implemented"])
        self.assertTrue(any("proves nothing" in x for x in res["limits"]))
        self.assertTrue(res["data"]["planned"])

    def test_it_returns_the_provenance_already_read_and_adds_no_signal(self):
        rep = {"media": {"file": {"name": "clip.mp4"}, "provenance": {"c2pa": {"claim_generator": ["Example Tool"]}, "exiftool": {"Software": "Example Editor 1.0"}},
                         "ai_signals": [{"signal": "C2PA digitalSourceType trainedAlgorithmicMedia", "tool": "c2patool"}]}}
        res = M.run_module("deepfake", M.deepfake_input(rep), {"release": "0.4.0"})
        self.assertEqual(res["signals"], [])         # the media step scored them already: counting them again would count one thing twice
        prov = res["data"]["provenance"][0]
        self.assertEqual(prov["file"], "clip.mp4")
        self.assertIn("C2PA digitalSourceType trainedAlgorithmicMedia", prov["provenance_signals_already_scored"])
        self.assertIn("claim_generator", json.dumps(prov["c2pa"]))

    def test_it_never_names_a_file_real_or_synthetic(self):
        res = M.run_module("deepfake", M.deepfake_input({"media": {"file": {"name": "a.mp4"}, "ai_signals": []}}))
        text = json.dumps(res).lower()
        self.assertNotIn("is a deepfake", text)
        self.assertNotIn("is real", text)
        self.assertEqual(res["status"], "SKIPPED")

    def test_the_command_reads_a_report_or_a_provenance_file(self):
        rep = self.put("rep.json", {"media": {"file": {"name": "clip.mp4"}, "provenance": {"c2pa": None}, "ai_signals": []}})
        code, out, err = run("deepfake", "--report", str(rep))
        self.assertEqual(code, 0, err)
        self.assertIn("SKIPPED", out)
        self.assertIn("not implemented in 0.4.0", out)
        prov = self.put("prov.json", {"provenance": {"file": "a.mp4", "c2pa": None}})
        code, out, _ = run("deepfake", "--provenance", str(prov), "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "SKIPPED")

    def test_the_command_wants_exactly_one_source(self):
        self.assertEqual(run("deepfake")[0], 2)
        rep = self.put("rep.json", {"provenance": {}})
        self.assertEqual(run("deepfake", "--report", str(rep), "--provenance", str(rep))[0], 2)

    def test_the_mcp_tool_works_without_input(self):
        out = fnbf_mcp.analyze_deepfake()
        self.assertEqual(out["result"]["status"], "SKIPPED")
        self.assertEqual(fnbf_mcp.analyze_deepfake({"c2pa": None, "file": "a.mp4"})["result"]["status"], "SKIPPED")


# --------------------------------------------------------------------------- the door, the host tools, the tools list

class Door(Base):
    def test_a_module_that_raises_is_a_failed_result_with_one_note(self):
        import fnbf_guru
        with mock.patch.object(fnbf_guru, "run", side_effect=RuntimeError("boom")):
            res = M.run_module("guru", {"text": "x"})
        self.assertEqual(res["status"], "FAILED")
        self.assertTrue(res["limits"] and "boom" in res["limits"][0])
        self.assertNotIn("Traceback", json.dumps(res))

    def test_an_answer_outside_the_family_format_is_failed(self):
        import fnbf_trend
        with mock.patch.object(fnbf_trend, "run", return_value={"module": "trend", "status": "MAYBE"}):
            self.assertEqual(M.run_module("trend", {})["status"], "FAILED")

    def test_an_unknown_module_is_refused(self):
        with self.assertRaises(M.ModuleInputError):
            M.run_module("sparkle", {})

    def test_host_tools_are_given_only_when_installed(self):
        none = {n: {"found": False} for n in fnbf_media.MEDIA_TOOLS}
        with mock.patch.object(fnbf_media, "tool_paths", return_value=none):
            ctx = M.host_ctx("0.4.0")
        self.assertEqual(ctx, {"release": "0.4.0"})
        some = dict(none, exiftool={"found": True, "path": "exiftool-fake"}, rapidocr={"found": True, "path": "rapidocr-fake"})
        calls = []

        def fake_runner(argv, timeout=300, cwd=None):
            calls.append(argv[0])
            return {"ok": True, "code": 0, "out": json.dumps([{"Software": "Example Editor 1.0", "GPSLatitude": "1", "CreateDate": "2026:11:30 10:00:00"}]), "err": ""}
        with mock.patch.object(fnbf_media, "tool_paths", return_value=some):
            ctx = M.host_ctx("0.4.0", runner=fake_runner)
        self.assertEqual(set(ctx), {"release", "ocr", "exiftool"})
        meta = ctx["exiftool"]("any.png")
        self.assertEqual(meta["status"], "OK")
        self.assertEqual(calls, ["exiftool-fake"])
        self.assertIn("Software", meta)
        self.assertNotIn("GPSLatitude", meta)        # location tags are never passed on

    def test_doctor_lists_the_modules_and_their_optional_tools(self):
        code, out, _ = run("doctor")
        self.assertEqual(code, 0)
        for word in ("modules (offline", "trend", "guru", "deepfake", "screenshot", "quote find"):
            self.assertIn(word, out)

    def test_the_mcp_tools_are_offline_read_only_and_pathless(self):
        names = [t[0] for t in fnbf_mcp.TOOLS]
        for n in ("analyze_trend", "analyze_guru", "analyze_deepfake", "find_quote", "check_screenshot"):
            self.assertIn(n, names)
        for name, desc, fn, schema in fnbf_mcp.TOOLS:
            if name.startswith("analyze_"):
                self.assertFalse({"path", "file", "folder", "dir", "url", "report", "run"} & set(schema["properties"]), name)
                self.assertTrue(desc)

    def test_the_old_sample_report_is_unchanged_by_all_of_this(self):
        rep = sample()
        self.assertEqual(S.validate(rep), [])
        self.assertEqual(fnbf_render.level(rep)["level"], 824)
        self.assertNotIn("spread", claim(rep, "C1")["checks"])


if __name__ == "__main__":
    unittest.main()
