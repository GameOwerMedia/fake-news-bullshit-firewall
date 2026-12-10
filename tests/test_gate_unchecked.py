"""The answer gate says what it did not check: a sentence with no citation, number, date, name or tag stays NON-FACTUAL,
is marked `checked: false`, and the header counts it; `--strict-untagged` requires a citation or a tag on every sentence.
Offline, fictional."""
import contextlib
import io
import json
import os
import tempfile
import unittest

from research_fixture_run import Fixture

import fnbf_deep
import fnbf_gate
import fnbf_mcp
import fnbf_render

# (sentence, kind) kinds: "fact" an uncited claim with no number, date or name; "opinion" an untagged opinion
UNCITED = [
    ("It was painted green last year.", "fact"),
    ("The bridge was painted green last year.", "fact"),
    ("The mayor resigned after the bridge collapsed.", "fact"),
    ("The company went bankrupt.", "fact"),
    ("Scientists found that the drug cures cancer.", "fact"),
    ("The vaccine causes infertility.", "fact"),
    ("The president signed the law on Tuesday.", "fact"),
    ("Police arrested the driver.", "fact"),
    ("The bridge is closed to traffic.", "fact"),
    ("The Harbour Bridge collapsed.", "fact"),
    ("Nobody was hurt.", "fact"),
    ("The tool is open source and free.", "fact"),
    ("The app steals your passwords.", "fact"),
    ("He admitted the fraud in court.", "fact"),
    ("This matters for commuters.", "opinion"),
    ("In short, the evidence is thin.", "opinion"),
    ("I think the bridge is beautiful.", "opinion"),
]
GOOD = "The Harbor Bridge in Marlowe Bay opened on 12 March 2024."


def _report(fx, sentences):
    return "\n\n".join(sentences) + "\n"


class UncheckedUntagged(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = Fixture()
        cls.cited = cls.fx.cite(GOOD + " [@p01:open]")

    @classmethod
    def tearDownClass(cls):
        cls.fx.close()

    def gate(self, sentences, **kw):
        return fnbf_gate.run_gate(self.fx.store, _report(self.fx, sentences), "mark", **kw)

    def by_text(self, out):
        return {s["text"].strip(): s for s in out["sentences"]}

    def test_default_keeps_the_labels_and_marks_the_fall_through_as_not_checked(self):
        out = self.gate([self.cited] + [s for s, _ in UNCITED])
        rows = self.by_text(out)
        fall = [s for s, _ in UNCITED if rows[s]["reason"] == fnbf_gate.UNTAGGED_REASON]
        self.assertGreaterEqual(len(fall), 11)                                      # the 11 uncited facts of the probe
        for s in fall:
            r = rows[s]
            self.assertEqual(r["label"], "NON-FACTUAL", s)                          # today's label is kept
            self.assertIs(r["checked"], False, s)
            self.assertIn("not checked: no citation, number, date, name or tag", r["flags"], s)
        self.assertEqual(out["header"]["unchecked_untagged"], len(fall))
        self.assertEqual(rows[self.cited]["checked"], True)
        self.assertNotIn("not checked: no citation, number, date, name or tag", rows[self.cited]["flags"])
        facts = [s for s, k in UNCITED if k == "fact"]
        today = [rows[s]["label"] for s in facts]                                   # as before: 11 NON-FACTUAL, 3 UNSUPPORTED
        self.assertEqual((today.count("NON-FACTUAL"), today.count("UNSUPPORTED")), (11, 3))
        self.assertEqual(sum(out["header"]["labels"].values()), len(out["sentences"]))

    def test_questions_tags_abstention_and_short_lines_are_unchecked_but_not_counted(self):
        out = self.gate(["Did the company go bankrupt?", "[opinion] The plan is wise.", "[summary] This note lists the findings.",
                         "Not found in the fetched sources.", "all good.", self.cited])
        rows = out["sentences"]
        self.assertEqual([r["label"] for r in rows[:5]], ["NON-FACTUAL"] * 5)
        self.assertEqual([r["checked"] for r in rows[:5]], [False] * 5)
        self.assertEqual([r["reason"] for r in rows[:5]],
                         ["question", "tagged opinion", "tagged summary", "abstention line", "too short to be a claim"])
        for r in rows[:5]:
            self.assertNotIn(fnbf_gate.UNCHECKED_FLAG, r["flags"])
        self.assertTrue(rows[5]["checked"])
        self.assertEqual(out["header"]["unchecked_untagged"], 0)

    def test_strict_untagged_makes_every_uncited_declarative_sentence_unsupported_at_g2(self):
        facts = [s for s, k in UNCITED if k == "fact"]
        opinions = [s for s, k in UNCITED if k == "opinion"]
        out = self.gate(facts + opinions, strict_untagged=True)
        rows = self.by_text(out)
        self.assertEqual(len(facts), 14)
        for s in facts + opinions:
            self.assertEqual((rows[s]["label"], rows[s]["gate"]), ("UNSUPPORTED", "G2"), s)
            self.assertTrue(rows[s]["checked"], s)
        self.assertEqual(out["header"]["unchecked_untagged"], 0)
        tagged = self.gate([f"[opinion] {s}" for s in opinions] + ["Did the company go bankrupt?"], strict_untagged=True)
        for r in tagged["sentences"]:
            self.assertEqual(r["label"], "NON-FACTUAL", r["text"])                  # tags, questions keep their treatment
            self.assertFalse(r["checked"], r["text"])
        self.assertEqual(tagged["header"]["unchecked_untagged"], 0)

    def test_the_opinion_sentences_are_counted_untagged_and_not_counted_when_tagged(self):
        opinions = [s for s, k in UNCITED if k == "opinion"]
        plain = self.gate(opinions)
        self.assertEqual(plain["header"]["unchecked_untagged"], len(opinions))
        tagged = self.gate([f"[opinion] {s}" for s in opinions])
        self.assertEqual(tagged["header"]["unchecked_untagged"], 0)
        self.assertEqual([s["label"] for s in tagged["sentences"]], ["NON-FACTUAL"] * len(opinions))

    def test_header_line_in_the_text_and_the_count_in_the_json_summary(self):
        out = self.gate(["The company went bankrupt.", "The vaccine causes infertility.", self.cited])
        self.assertEqual(out["header"]["unchecked_untagged"], 2)
        head = out["gated_report"].split("\n\n")[0]
        self.assertIn("> Not checked (no citation or tag): 2. Run the gate with --strict-untagged to require a citation or a tag on every sentence.", head)
        self.assertIn("Non-factual: 2.", head)                                       # the existing count lines stay as they are
        zero = self.gate([self.cited])
        self.assertEqual(zero["header"]["unchecked_untagged"], 0)
        zero_head = zero["gated_report"].split("\n\n")[0]
        self.assertIn("> Not checked (no citation or tag): 0.", zero_head)
        self.assertNotIn("--strict-untagged", zero_head)                             # the hint only when the count is above zero
        self.assertIn("unchecked_untagged", json.loads(json.dumps(zero["header"])))

    def test_a_report_gate_adds_the_count_up_and_render_shows_it_in_both_languages(self):
        from helpers import sample
        rep = sample()
        for c in rep["claims"]:
            c["rationale"] = ""
        rep["claims"][0]["rationale"] = f"{self.cited} The company went bankrupt. The app steals your passwords."
        rep["claims"][1]["rationale"] = f"{self.cited} The vaccine causes infertility."
        out = fnbf_deep.gate_report(self.fx.store, rep)
        gate = out["answer_gate"]
        self.assertEqual(gate["header"]["unchecked_untagged"], 3)
        self.assertEqual(gate["claims"][str(rep["claims"][0]["id"])]["unchecked_untagged"], 2)
        en = fnbf_render.render_markdown(out, "en")
        self.assertIn("Not checked (no citation or tag): 3. Run the gate with --strict-untagged", en)
        pl = fnbf_render.render_markdown(out, "pl")
        self.assertIn("Niesprawdzone (bez cytatu ani znacznika): 3.", pl)
        strict = fnbf_deep.gate_report(self.fx.store, rep, strict_untagged=True)["answer_gate"]["header"]
        self.assertEqual(strict["unchecked_untagged"], 0)
        self.assertEqual(strict["labels"]["UNSUPPORTED"], 3)
        self.assertIn("Not checked (no citation or tag): 0.", fnbf_render.render_markdown(fnbf_deep.gate_report(self.fx.store, rep, strict_untagged=True), "en"))

    def test_an_older_report_without_the_count_renders_without_the_line(self):
        from helpers import sample
        rep = sample()
        rep["answer_gate"] = {"header": {"sentences": 1, "factual": 1, "labels": {"SUPPORTED-BY-SPAN": 1}, "entailment": "entailment not checked"}}
        self.assertNotIn("Not checked (no citation or tag)", fnbf_render.render_markdown(rep, "en"))


class StrictSwitchSurface(unittest.TestCase):
    def help_of(self, main, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(argv)
        return " ".join(buf.getvalue().split())

    def test_the_switch_is_listed_in_help_with_its_text(self):
        for main, argv in ((fnbf_gate.main, ["check", "--help"]), (fnbf_deep.gate_main, ["check", "--help"])):
            text = self.help_of(main, argv)
            self.assertIn("--strict-untagged", text)
            self.assertIn("require a citation or a tag on every declarative sentence", text)
            self.assertIn("the header counts it as not checked", text)

    def test_the_skill_workflow_runs_the_gate_with_the_switch(self):
        from helpers import ROOT
        skill = (ROOT / "skills" / "fake-news-bullshit-firewall" / "SKILL.md").read_text(encoding="utf-8")
        gate_steps = [ln for ln in skill.splitlines() if "gate check" in ln and "--report-json" in ln]
        self.assertTrue(gate_steps)
        for ln in gate_steps:
            self.assertIn("--strict-untagged", ln)
        self.assertIn("[opinion]", skill)
        self.assertIn("[summary]", skill)

    def test_the_evidence_items_help_says_it_is_a_path(self):
        import fnbf_research
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fnbf_research.main(["evidence", "--help"])
        self.assertIn("path to a JSON file with [", " ".join(buf.getvalue().split()))

    def test_the_mcp_tool_takes_a_boolean_and_passes_it_through(self):
        tool = next(t for t in fnbf_mcp.TOOLS if t[0] == "gate_check")
        prop = tool[3]["properties"]["strict_untagged"]
        self.assertEqual((prop["type"], prop["default"]), ("boolean", False))
        self.assertNotIn("strict_untagged", tool[3]["required"])
        with tempfile.TemporaryDirectory() as td:
            old = os.environ.get("FNBF_HOME")
            os.environ["FNBF_HOME"] = td
            try:
                run = fnbf_mcp.research_init("What opened on 12 March 2024?")["run"]
                text = "The company went bankrupt.\n\nThe vaccine causes infertility."
                default = fnbf_mcp._call_tool("gate_check", {"run": run, "report": text})
                self.assertEqual(default["header"]["unchecked_untagged"], 2)
                self.assertEqual([s["label"] for s in default["sentences"]], ["NON-FACTUAL", "NON-FACTUAL"])
                strict = fnbf_mcp._call_tool("gate_check", {"run": run, "report": text, "strict_untagged": True})
                self.assertEqual(strict["header"]["unchecked_untagged"], 0)
                self.assertEqual([(s["label"], s["gate"]) for s in strict["sentences"]], [("UNSUPPORTED", "G2")] * 2)
            finally:
                os.environ.pop("FNBF_HOME", None) if old is None else os.environ.__setitem__("FNBF_HOME", old)


if __name__ == "__main__":
    unittest.main()
