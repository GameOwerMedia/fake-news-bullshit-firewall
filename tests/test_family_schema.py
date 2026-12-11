"""Schema additions of 0.4.0: optional checks, the two verified-only manipulation codes, signal fields and the family block.
Offline; runs under unittest and pytest. Old reports must validate and keep their level."""
import copy
import json
import unittest

from helpers import ROOT, claim, sample

import fnbf_render
import fnbf_schema as S


def with_flag(code, stance="SUPPORTS", source_type="SECONDARY", excerpt=None):
    rep = sample()
    c = claim(rep, "C2")
    c["manipulation"] = [code]
    c["evidence"] = [{"url": "https://example.com/a", "source_type": source_type, "stance": stance, "accessed": "2026-03-05"}]
    if excerpt is not None:
        c["evidence"][0]["excerpt"] = excerpt
    c["confidence"] = "MEDIUM"
    return rep


class OldReportsStayValid(unittest.TestCase):
    def test_the_stored_reports_validate_and_keep_their_level(self):
        for path, level in (("examples/sample-report.json", 824),):
            rep = json.loads((ROOT / path).read_text(encoding="utf-8"))
            self.assertEqual(S.validate(rep, final=True), [], path)
            self.assertEqual(fnbf_render.level(rep)["level"], level)
        rep = json.loads((ROOT / "examples" / "research-demo" / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(S.validate(rep), [])

    def test_a_new_claim_skeleton_is_unchanged(self):
        self.assertEqual(set(S.new_claim("C1", "x")["checks"]), set(S.CHECK_KEYS))


class VerifiedOnlyCodes(unittest.TestCase):
    def test_both_codes_are_known_and_counted_like_any_other_flag(self):
        self.assertIn("SYNTHETIC_MEDIA", S.MANIPULATION)
        self.assertIn("FAKE_SCREENSHOT", S.MANIPULATION)
        rep = sample()
        c = claim(rep, "C2")
        before = fnbf_render.claim_points(c)
        c["manipulation"] = ["SYNTHETIC_MEDIA"]
        self.assertEqual(fnbf_render.claim_points(c)[1] - before[1], fnbf_render.MANIPULATION_POINTS)
        c["manipulation"] = ["SYNTHETIC_MEDIA", "FAKE_SCREENSHOT", "FALSE_DATE", "FALSE_LOCATION"]
        self.assertEqual(fnbf_render.claim_points(c)[1], fnbf_render.MANIPULATION_CAP)

    def test_accepted_with_a_refuting_source_that_has_an_excerpt(self):
        for source_type in ("SECONDARY", "PRIMARY"):
            self.assertEqual(S.validate(with_flag("SYNTHETIC_MEDIA", stance="REFUTES", source_type=source_type, excerpt="The clip is from 2019.")), [])
            self.assertEqual(S.validate(with_flag("FAKE_SCREENSHOT", stance="REFUTES", source_type=source_type, excerpt="We never posted this.")), [])

    def test_refused_when_the_refuting_source_has_no_usable_excerpt(self):
        for excerpt in (None, "", "   ", "\n\t", 5, ["x"]):
            for code in ("SYNTHETIC_MEDIA", "FAKE_SCREENSHOT"):
                rep = with_flag(code, stance="REFUTES")
                if excerpt is not None:
                    claim(rep, "C2")["evidence"][0]["excerpt"] = excerpt
                errs = S.validate(rep)
                self.assertEqual(len(errs), 1, (code, excerpt))
                self.assertIn("REFUTES", errs[0])

    def test_a_primary_source_that_does_not_refute_is_not_enough(self):
        for stance in ("SUPPORTS", "CONTEXT", "NEUTRAL"):
            for excerpt in (None, "An unrelated official page."):
                for code in ("SYNTHETIC_MEDIA", "FAKE_SCREENSHOT"):
                    errs = S.validate(with_flag(code, stance=stance, source_type="PRIMARY", excerpt=excerpt))
                    self.assertEqual(len(errs), 1, (code, stance, excerpt))
                    self.assertIn("REFUTES", errs[0])

    def test_refused_without_either(self):
        errs = S.validate(with_flag("SYNTHETIC_MEDIA"))
        self.assertEqual(len(errs), 1)
        self.assertIn("REFUTES", errs[0])
        self.assertTrue(S.validate(with_flag("FAKE_SCREENSHOT")))

    def test_the_refuting_evidence_must_be_in_the_same_claim(self):
        rep = with_flag("FAKE_SCREENSHOT", stance="SUPPORTS")
        claim(rep, "C1")["evidence"] = [{"url": "https://example.com/b", "source_type": "PRIMARY", "stance": "REFUTES", "accessed": "2026-03-05", "excerpt": "It never happened."}]
        errs = [e for e in S.validate(rep) if "FAKE_SCREENSHOT" in e]
        self.assertEqual(len(errs), 1)
        self.assertTrue(errs[0].startswith("claims[1]"), errs[0])

    def test_refused_with_no_evidence_at_all(self):
        rep = sample()
        c = claim(rep, "C2")
        c["manipulation"] = ["FAKE_SCREENSHOT"]
        c["evidence"], c["verdict"], c["confidence"] = [], "UNVERIFIABLE", "LOW"
        self.assertTrue(any("FAKE_SCREENSHOT" in e for e in S.validate(rep)))

    def test_the_other_codes_need_nothing_extra(self):
        self.assertEqual(S.validate(with_flag("FALSE_DATE")), [])

    def test_an_unhashable_code_is_an_error_not_a_crash(self):
        rep = sample()
        claim(rep, "C2")["manipulation"] = [list("x")]
        self.assertTrue(any("manipulation" in e for e in S.validate(rep)))


class OptionalChecks(unittest.TestCase):
    def test_spread_and_screenshot_are_accepted(self):
        rep = sample()
        c = claim(rep, "C2")
        c["checks"]["spread"] = {"status": "PARTIAL", "note": "low sample", "band": "MIXED"}
        c["checks"]["screenshot"] = {"status": "FAIL", "note": "", "hints": [{"kind": "handle_lookalike"}]}
        self.assertEqual(S.validate(rep), [])

    def test_an_unknown_check_is_still_refused(self):
        rep = sample()
        claim(rep, "C2")["checks"]["vibes"] = {"status": "PASS", "note": ""}
        self.assertTrue(any("vibes" in e for e in S.validate(rep)))

    def test_bad_status_band_and_hints_are_refused(self):
        for bad in ({"status": "GOOD"}, {"status": "PASS", "band": "FAKE"}):
            rep = sample()
            claim(rep, "C2")["checks"]["spread"] = bad
            self.assertTrue(S.validate(rep), bad)
        rep = sample()
        claim(rep, "C2")["checks"]["screenshot"] = {"status": "PASS", "hints": "none"}
        self.assertTrue(S.validate(rep))

    def test_a_spread_result_adds_no_points(self):
        rep = sample()
        base = fnbf_render.level(rep)["level"]
        claim(rep, "C2")["checks"]["spread"] = {"status": "FAIL", "note": "", "band": "PUSHED_LIKELY"}
        self.assertEqual(fnbf_render.level(rep)["level"], base)


class SignalFields(unittest.TestCase):
    def sig(self, **kw):
        rep = sample()
        claim(rep, "C2")["ai_signals"] = [{"signal": "C2PA digitalSourceType trainedAlgorithmicMedia", **kw}]
        return S.validate(rep)

    def test_confidence_and_modality(self):
        self.assertEqual(self.sig(), [])
        self.assertEqual(self.sig(confidence=0.7, modality="media"), [])
        self.assertEqual(self.sig(confidence=0, modality=None), [])
        for bad in ({"confidence": 1.2}, {"confidence": -0.1}, {"confidence": "high"}, {"confidence": True}, {"confidence": float("nan")}, {"modality": "audio"}):
            self.assertTrue(self.sig(**bad), bad)

    def test_a_signal_still_carries_no_verdict(self):
        self.assertTrue(self.sig(verdict="FAKE"))


class FamilyBlock(unittest.TestCase):
    def block(self, rep=None):
        return S.family_block(rep or sample(), version="0.4.0")

    def test_the_shape_is_the_family_contract(self):
        b = self.block()
        self.assertEqual(list(b), ["schema", "firewall", "version", "subject", "level", "max", "label", "status", "parts", "findings", "signals", "limits"])
        self.assertEqual((b["schema"], b["firewall"], b["version"], b["max"], b["label"], b["status"]), ("bf.verdict/1", "fnbf", "0.4.0", 999, None, "OK"))
        self.assertEqual(b["subject"], {"type": "post", "ref": "https://example.com/posts/acme-town-sample", "retrieved": "2026-03-05"})
        self.assertEqual(set(b["parts"][0]), {"key", "part", "points", "max", "evidence"})
        self.assertEqual(set(b["findings"][0]), {"id", "kind", "verdict", "confidence", "rationale", "evidence"})
        self.assertEqual(set(b["findings"][0]["evidence"][0]), {"url", "source_type", "stance", "accessed", "excerpt"})
        self.assertIsInstance(b["limits"], list)
        json.dumps(b)

    def test_the_level_equals_the_renderer_and_the_parts_add_up_to_it(self):
        for rep in (sample(), with_flag("FALSE_DATE")):
            b = self.block(rep)
            self.assertEqual(b["level"], fnbf_render.level(rep)["level"])
            self.assertEqual(sum(p["points"] for p in b["parts"]), b["level"])
            for p in b["parts"]:
                self.assertTrue(0 <= p["points"] <= p["max"], p)
            self.assertTrue(0 <= b["level"] <= b["max"])

    def test_it_is_deterministic(self):
        self.assertEqual(json.dumps(self.block()), json.dumps(self.block()))

    def test_manipulation_flags_are_written_into_the_rationale_and_findings_keep_the_verdict(self):
        f = {x["id"]: x for x in self.block()["findings"]}
        self.assertIn("Manipulation flags: OUT_OF_CONTEXT_QUOTE.", f["C1"]["rationale"])
        self.assertEqual(f["C1"]["verdict"], "FALSE")

    def test_an_unjudged_claim_has_a_null_verdict(self):
        rep = sample()
        rep["claims"].append(S.new_claim("C9", "I think the bridge is ugly.", "OPINION"))
        rep["claims"].append(S.new_claim("C10", "A draft claim.", "FACT"))
        f = {x["id"]: x for x in self.block(rep)["findings"]}
        self.assertIsNone(f["C9"]["verdict"])
        self.assertIsNone(f["C10"]["verdict"])
        self.assertEqual(self.block(rep)["status"], "PARTIAL")

    def test_blocked_and_empty_reports(self):
        rep = S.new_report("", "https://example.com/x")
        self.assertEqual(self.block(rep)["status"], "SKIPPED")
        for why, status in (("BLOCKED_BY_SITE (a login wall)", "BLOCKED_BY_SITE"), ("UNREACHABLE (timeout)", "UNREACHABLE"),
                            ("DISALLOWED_BY_ROBOTS (x)", "BLOCKED_BY_SITE"), ("NO_TEXT (x)", "SKIPPED")):
            rep["scope_note"] = f"The page could not be read: {why}. No claims were extracted and nothing was guessed."
            self.assertEqual(self.block(rep)["status"], status, why)
        self.assertEqual(self.block(rep)["level"], 0)

    def test_every_claim_unreachable_is_unreachable(self):
        rep = sample()
        for c in rep["claims"]:
            c["verdict"], c["confidence"], c["evidence"], c["manipulation"] = "UNREACHABLE", "LOW", [], []
        self.assertEqual(self.block(rep)["status"], "UNREACHABLE")

    def test_the_subject_ref_is_a_hash_when_there_is_no_address(self):
        rep = sample()
        rep["subject"]["url"] = ""
        ref = self.block(rep)["subject"]["ref"]
        self.assertRegex(ref, r"^[0-9a-f]{64}$")
        rep["subject"]["type"] = "statement"
        self.assertEqual(self.block(rep)["subject"]["type"], "claim")

    def test_signals_carry_confidence_modality_and_context_only_notes(self):
        rep = sample()
        c = claim(rep, "C4")
        c["ai_signals"] = [{"signal": "tool says generated", "tool": "x", "confidence": 0.8, "modality": "media", "note": "n"},
                           {"signal": "no confidence given"}]
        c["checks"]["spread"] = {"status": "PARTIAL", "note": "", "band": "PUSHED_LIKELY", "confidence": 0.6,
                                 "signals": [{"kind": "TREND_TEXT_CLONES", "confidence": 0.8, "evidence": ["12 of 40 posts are near-identical"], "note": "n"}]}
        sig = self.block(rep)["signals"]
        by = {s["kind"]: s for s in sig}
        self.assertEqual((by["tool says generated"]["confidence"], by["tool says generated"]["modality"]), (0.8, "media"))
        self.assertIsNone(by["no confidence given"]["confidence"])
        self.assertIsNone(by["SPREAD_PUSHED_LIKELY"]["confidence"])         # the band is a summary: the module's own signals carry the confidences
        self.assertEqual(by["TREND_TEXT_CLONES"]["confidence"], 0.8)
        self.assertTrue(by["TREND_TEXT_CLONES"]["note"].startswith("context only, 0 points"))
        self.assertIn("0 points", by["SPREAD_PUSHED_LIKELY"]["note"])
        for s in sig:
            self.assertEqual(set(s), {"kind", "confidence", "modality", "evidence", "note"})

    def test_no_secret_shaped_text_is_invented(self):
        text = json.dumps(self.block())
        for needle in ("api_key", "token", "password", "C:" + chr(92), "/home/"):
            self.assertNotIn(needle, text.lower())


class StoredFamilyBlock(unittest.TestCase):
    def test_a_fresh_block_validates_and_a_stale_one_is_refused(self):
        rep = sample()
        rep["family"] = S.family_block(rep, version="0.4.0")
        self.assertEqual(S.validate(rep, final=True), [])
        stale = copy.deepcopy(rep)
        claim(stale, "C2")["verdict"] = "FALSE"
        claim(stale, "C2")["confidence"] = "HIGH"
        errs = S.validate(stale)
        self.assertEqual(len(errs), 1)
        self.assertIn("stale", errs[0])

    def test_a_block_from_another_version_is_not_stale(self):
        rep = sample()
        rep["family"] = S.family_block(rep, version="0.3.9")
        self.assertEqual(S.validate(rep), [])

    def test_a_block_that_is_not_an_object_is_refused(self):
        rep = sample()
        rep["family"] = "yes"
        self.assertTrue(S.validate(rep))

    def test_the_scale_constants_agree(self):
        self.assertEqual(S.MAX_LEVEL_FAMILY, fnbf_render.MAX_LEVEL)


if __name__ == "__main__":
    unittest.main()
