import unittest

import helpers  # noqa: F401
from helpers import ROOT, claim, sample

import fnbf_render as R
import fnbf_schema as S


class LevelTests(unittest.TestCase):
    def rep(self, *verdicts, centrality=2, manip=()):
        r = S.new_report("t", "https://example.com/t")
        for i, v in enumerate(verdicts, 1):
            c = S.new_claim(f"C{i}", "x")
            c.update(verdict=v, centrality=centrality, manipulation=list(manip))
            r["claims"].append(c)
        return r

    def test_extremes(self):
        self.assertEqual(R.level(self.rep("TRUE"))["level"], 0)
        self.assertEqual(R.level(self.rep("FALSE", "FALSE"))["level"], 999)
        self.assertEqual(R.level(S.new_report("t", ""))["level"], 0)

    def test_opinions_never_count(self):
        r = self.rep("TRUE")
        o = S.new_claim("C9", "I think it is bad", "OPINION")
        r["claims"].append(o)
        self.assertEqual(R.level(r)["level"], 0)
        self.assertEqual(R.level(r)["fact_claims"], 1)

    def test_centrality_weights(self):
        r = self.rep("FALSE", "TRUE")
        claim(r, "C1")["centrality"] = 3
        claim(r, "C2")["centrality"] = 1
        self.assertEqual(R.level(r)["level"], round(999 * 3 / 4))

    def test_manipulation_adds_but_caps(self):
        base = R.level(self.rep("MIXED"))["level"]
        flagged = R.level(self.rep("MIXED", manip=("RECYCLED_MEDIA", "FALSE_DATE")))["level"]
        self.assertGreater(flagged, base)
        many = R.level(self.rep("FALSE", manip=tuple(S.MANIPULATION)))["level"]
        self.assertEqual(many, 999)  # never above the scale

    def test_unreachable_adds_nothing_but_is_counted(self):
        lv = R.level(self.rep("UNREACHABLE"))
        self.assertEqual((lv["level"], lv["unreachable"]), (0, 1))

    def test_deterministic_and_sample_value(self):
        self.assertEqual(R.level(sample()), R.level(sample()))
        self.assertEqual(R.level(sample())["level"], 824)


class RenderTests(unittest.TestCase):
    def test_sample_markdown_is_committed_and_current(self):
        committed = (ROOT / "examples" / "sample-report.md").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(committed, R.render_markdown(sample(), "en"))

    def test_opinion_is_labelled_not_judged(self):
        md = R.render_markdown(sample(), "en")
        self.assertIn("NOT_A_CLAIM (labelled, not judged)", md)
        self.assertNotIn("OPINION | FALSE", md)

    def test_ai_signals_shown_as_evidence(self):
        md = R.render_markdown(sample(), "en")
        self.assertIn("AI-generation signals (evidence, not a verdict)", md)

    def test_polish_labels(self):
        md = R.render_markdown(sample(), "pl")
        self.assertIn("Raport FNBF", md)
        self.assertIn("oznaczone, nie oceniane", md)

    def test_table_cells_are_escaped(self):
        r = sample()
        claim(r, "C2")["text"] = "a | b\nc"
        md = R.render_markdown(r, "en")
        self.assertIn("a \\| b c", md)

    def test_every_claim_is_rendered_with_sources(self):
        md = R.render_markdown(sample(), "en")
        for c in sample()["claims"]:
            self.assertIn(f"### {c['id']}:", md)
            for e in c["evidence"]:
                self.assertIn(e["url"], md)



class DraftLevelTests(unittest.TestCase):
    def test_unchecked_claims_leave_the_arithmetic(self):
        r = S.new_report("t", "https://example.com/t")
        for i, v in enumerate(("FALSE", "UNCHECKED", "UNCHECKED"), 1):
            c = S.new_claim(f"C{i}", "x")
            c["verdict"] = v
            r["claims"].append(c)
        lv = R.level(r)
        self.assertEqual((lv["level"], lv["fact_claims"], lv["checked"], lv["unchecked"]), (R.MAX_LEVEL, 3, 1, 2))
        self.assertIn("2 of 3", R.level_text(lv))

    def test_level_is_na_not_zero_when_nothing_is_judged(self):
        r = S.new_report("t", "https://example.com/t")
        self.assertIn("no FACT or QUOTE claims", R.level_text(R.level(r)))
        r["claims"].append(S.new_claim("C1", "x"))
        self.assertEqual(R.level_text(R.level(r)), "n/a (1 FACT/QUOTE claims still unchecked)")
        self.assertIn("n/d", R.level_text(R.level(r), "pl"))
        self.assertIn("Draft:", R.render_markdown(r, "en"))


if __name__ == "__main__":
    unittest.main()
