import unittest

import helpers  # noqa: F401
from helpers import sample

import fnbf_mcp as M


class McpToolTests(unittest.TestCase):
    """The tool functions work without the optional MCP SDK."""

    def test_extract(self):
        self.assertIn("candidates", M.extract_claims("The rate is 20%."))
        self.assertIn("error", M.extract_claims("  "))

    def test_validate_and_render(self):
        self.assertTrue(M.validate_report(sample())["valid"])
        out = M.render_report(sample(), "en")
        self.assertEqual(out["level"]["level"], 824)
        self.assertIn("# FNBF report", out["markdown"])
        bad = sample()
        bad["claims"][4]["verdict"] = "FALSE"
        self.assertEqual(M.render_report(bad)["error"], "invalid report")
        self.assertIn("error", M.render_report(sample(), "xx"))

    def test_crossexam_tools(self):
        import json
        import os
        import test_evidence as TE
        rep = TE.report_with(TE.fact("C1", "Bombs killed 72 people in Komyshuvakha."))
        old = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("FNBF_")}
        try:
            os.environ["FNBF_JUDGE_A"], os.environ["FNBF_JUDGE_B"] = "gpt-5", "o3"
            self.assertEqual(M.crossexam_judges()["mode"], "single_family")
            pr = M.crossexam_prompt(rep, "A")
            self.assertIn("single-family check, lower confidence", pr["notice"])
            a, b = TE.judge("A", "openai", [("C1", "TRUE", "HIGH")]), TE.judge("B", "OpenAI", [("C1", "TRUE", "HIGH")])
            self.assertEqual(M.crossexam_merge(json.loads(json.dumps(rep)), a, b)["error"], "refused")
            ok = M.crossexam_merge(rep, a, b, allow_single_family=True)
            self.assertEqual(ok["notice"], "single-family check, lower confidence")
            self.assertEqual(ok["problems"], [])
        finally:
            for k in [k for k in os.environ if k.startswith("FNBF_")]:
                del os.environ[k]
            os.environ.update(old)

    def test_server_needs_sdk_or_builds(self):
        try:
            import mcp  # noqa: F401
        except ImportError:
            with self.assertRaises(SystemExit):
                M.build_server()


if __name__ == "__main__":
    unittest.main()
