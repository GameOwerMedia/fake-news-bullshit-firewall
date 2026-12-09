"""Provider-agnostic judges: configuration, family rule, single-family degrade (never silent)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import fnbf
import fnbf_crossexam as CX
import fnbf_render as R
import fnbf_schema as S
import test_evidence as TE


class FamilyTests(unittest.TestCase):
    def test_vendor_and_model_names_map_to_one_family(self):
        for fam, model in (("Anthropic", "x"), ("", "claude-opus-4"), ("", "gpt-5"), ("openai", ""), ("", "o3-mini"), ("", "gemini-2.5-pro"),
                           ("", "grok-4"), ("", "llama3.1-70b"), ("", "qwen2.5"), ("", "deepseek-r1"), ("", "mistral-large")):
            self.assertTrue(CX.normalize_family(fam, model))
        self.assertEqual(CX.normalize_family("Anthropic", ""), CX.normalize_family("", "claude-sonnet"))
        self.assertEqual(CX.normalize_family("", "gpt-5"), "openai")
        self.assertEqual(CX.normalize_family("", "o3-mini"), "openai")
        self.assertEqual(CX.normalize_family("", "gemini-2.5-pro"), "google")

    def test_unknown_families_stay_as_declared_and_no_false_matches(self):
        self.assertEqual(CX.normalize_family("MyLab", "mylab-1"), "mylab")
        self.assertEqual(CX.normalize_family("proto3x", ""), "proto3x")
        self.assertEqual(CX.normalize_family("metadata-co", ""), "metadata-co")

    def test_spec_parsing(self):
        self.assertEqual(CX.parse_judge_spec("openai:gpt-5")["family"], "openai")
        self.assertEqual(CX.parse_judge_spec("claude-opus-4")["family"], "anthropic")
        self.assertEqual(CX.parse_judge_spec("acme:foo")["family"], "acme")
        self.assertEqual(CX.parse_judge_spec(""), {})


class StatusTests(unittest.TestCase):
    def test_two_families_is_a_real_cross_check(self):
        st = CX.judges_status({"FNBF_JUDGE_A": "anthropic:claude-opus-4", "FNBF_JUDGE_B": "openai:gpt-5"})
        self.assertEqual((st["mode"], st["notice"]), ("two_family", ""))

    def test_same_family_degrades_with_a_notice(self):
        st = CX.judges_status({"FNBF_JUDGE_A": "claude-opus-4", "FNBF_JUDGE_B": "anthropic:claude-haiku"})
        self.assertEqual(st["mode"], "single_family")
        self.assertIn("single-family check, lower confidence", st["notice"])

    def test_one_or_no_judge_is_visible(self):
        self.assertEqual(CX.judges_status({"FNBF_JUDGE_A": "gpt-5"})["mode"], "one_judge")
        st = CX.judges_status({})
        self.assertEqual(st["mode"], "unconfigured")
        self.assertTrue(st["notice"])

    def test_judges_file_and_env_precedence(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "judges.json").write_text(json.dumps({"A": "google:gemini-2.5", "B": "xai:grok-4"}), encoding="utf-8")
            self.assertEqual(CX.judges_status({}, home=d)["mode"], "two_family")
            st = CX.judges_status({"FNBF_JUDGE_B": "gemini-2.0"}, home=d)
            self.assertEqual(st["mode"], "single_family")

    def test_opt_in_env(self):
        self.assertFalse(CX.single_family_allowed({}))
        self.assertTrue(CX.single_family_allowed({"FNBF_ALLOW_SINGLE_FAMILY": "1"}))


class SingleFamilyMergeTests(unittest.TestCase):
    def rep(self):
        return TE.report_with(TE.fact("C1", "Bombs killed 72 people in Komyshuvakha."))

    def test_refused_by_default_with_a_hint(self):
        r = CX.merge(self.rep(), TE.judge("A", "Anthropic", [("C1", "TRUE", "HIGH")]), TE.judge("B", "claude", [("C1", "TRUE", "HIGH")]))
        self.assertTrue(any("--allow-single-family" in e for e in r["errors"]))

    def test_different_spelling_of_one_vendor_is_still_one_family(self):
        a = TE.judge("A", "x-lab", [("C1", "TRUE", "HIGH")]); a["judge"]["model"] = "claude-opus-4"
        b = TE.judge("B", "y-lab", [("C1", "TRUE", "HIGH")]); b["judge"]["model"] = "claude-haiku-4"
        r = CX.merge(self.rep(), a, b)
        self.assertTrue(r["errors"])

    def test_opt_in_is_labelled_and_lower_confidence(self):
        rep = self.rep()
        r = CX.merge(rep, TE.judge("A", "openai", [("C1", "TRUE", "HIGH")]), TE.judge("B", "OpenAI", [("C1", "TRUE", "HIGH")]),
                     allow_single_family=True)
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["summary"]["notice"], "single-family check, lower confidence")
        self.assertEqual(rep["cross_exam_notice"], "single-family check, lower confidence")
        c = rep["claims"][0]
        self.assertEqual(c["confidence"], "MEDIUM")  # HIGH (primary source) minus one step for the single family
        self.assertEqual(c["cross_exam"]["mode"], "single_family")
        self.assertEqual(S.validate(rep), [])
        md = R.render_markdown(rep, "en")
        self.assertEqual(md.count("single-family check, lower confidence") >= 2, True)

    def test_two_families_is_unlabelled(self):
        rep = self.rep()
        CX.merge(rep, TE.judge("A", "anthropic", [("C1", "TRUE", "HIGH")]), TE.judge("B", "openai", [("C1", "TRUE", "HIGH")]), allow_single_family=True)
        self.assertNotIn("cross_exam_notice", rep)
        self.assertEqual(rep["claims"][0]["cross_exam"]["mode"], "two_family")

    def test_schema_rejects_same_family_without_the_label(self):
        rep = self.rep()
        CX.merge(rep, TE.judge("A", "openai", [("C1", "TRUE", "HIGH")]), TE.judge("B", "gpt", [("C1", "TRUE", "HIGH")]), allow_single_family=True)
        del rep["claims"][0]["cross_exam"]["notice"]
        self.assertTrue(any("different model families" in e for e in S.validate(rep)))


class CliTests(unittest.TestCase):
    def run_cli(self, argv, env):
        out, err = io.StringIO(), io.StringIO()
        old = dict(os.environ)
        for k in [k for k in os.environ if k.startswith("FNBF_")]:
            del os.environ[k]
        os.environ.update(env)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = fnbf.main(argv)
                except SystemExit as e:
                    code = e.code
        finally:
            os.environ.clear(); os.environ.update(old)
        return code, out.getvalue(), err.getvalue()

    def test_judges_command_reports_mode_and_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, err = self.run_cli(["crossexam", "judges"], {"FNBF_HOME": d, "FNBF_JUDGE_A": "gpt-5", "FNBF_JUDGE_B": "gemini-2.5"})
            self.assertEqual((code, json.loads(out)["mode"]), (0, "two_family"))
            code, out, err = self.run_cli(["crossexam", "judges"], {"FNBF_HOME": d, "FNBF_JUDGE_A": "gpt-5", "FNBF_JUDGE_B": "o3"})
            self.assertEqual(code, 3)
            self.assertIn("single-family check, lower confidence", err)

    def test_merge_cli_refuses_then_labels_on_opt_in(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            rep = TE.report_with(TE.fact("C1", "Bombs killed 72 people in Komyshuvakha."))
            (d / "r.json").write_text(json.dumps(rep), encoding="utf-8")
            (d / "a.json").write_text(json.dumps(TE.judge("A", "openai", [("C1", "TRUE", "MEDIUM")])), encoding="utf-8")
            (d / "b.json").write_text(json.dumps(TE.judge("B", "openai", [("C1", "TRUE", "MEDIUM")])), encoding="utf-8")
            argv = ["crossexam", "merge", str(d / "r.json"), str(d / "a.json"), str(d / "b.json")]
            code, out, err = self.run_cli(argv, {"FNBF_HOME": str(d)})
            self.assertEqual(code, 1)
            code, out, err = self.run_cli(argv + ["--allow-single-family"], {"FNBF_HOME": str(d)})
            self.assertEqual(code, 0, err)
            self.assertIn("NOTICE: single-family check, lower confidence", out)
            code, out, err = self.run_cli(argv, {"FNBF_HOME": str(d), "FNBF_ALLOW_SINGLE_FAMILY": "1"})
            self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
