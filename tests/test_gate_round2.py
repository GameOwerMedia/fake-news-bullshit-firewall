"""Answer gate: numbers written as one character (a fraction, a superscript, a circled number), short sentences under
--strict-untagged, and independence counted over origins. Offline: temp folders only. Run: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "fake-news-bullshit-firewall" / "scripts"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))

import fnbf_gate  # noqa: E402
import fnbf_research as cr  # noqa: E402
import fnbf_store as cs  # noqa: E402

PAD = "The harbour council met on a cold morning to discuss ferry schedules, maintenance budgets, and pier safety rules. "
HALF = chr(0xBD)
QUARTER = chr(0xBC)
SUP8 = chr(0x2078)
CIRCLED2 = chr(0x2461)


SUP2, SUP3 = chr(0xB2), chr(0xB3)
SUB2 = chr(0x2082)
ROMAN4 = chr(0x2163)
ARABIC3 = chr(0x663)


def make_run(sources: dict[str, str]):
    tmp = tempfile.TemporaryDirectory(prefix="gate-r2-")
    st = cs.RunStore.create(Path(tmp.name) / "run", "Test question?", window={"from": "2024-01-01"})
    st.set_plan({"subquestions": [{"id": "Q1", "question": "Test subquestion?", "needs_primary": False}]})
    eng = cr.Engine(st, http_get=lambda u: (_ for _ in ()).throw(cr.FetchRefused("offline")))
    sids = {url: eng.add_text(url, text)["source"] for url, text in sources.items()}
    return tmp, st, eng, sids


class NumberCharacterTests(unittest.TestCase):
    def test_a_number_written_with_a_number_character_is_a_token_as_written(self):
        f = fnbf_gate.number_tokens
        self.assertEqual(f("a " + HALF + " b"), [HALF])
        self.assertEqual(f("a 1" + HALF + " b"), ["1" + HALF])
        self.assertEqual(f("10" + SUP8), ["10" + SUP8])                       # never turned into 108
        self.assertEqual(f("U" + SUP2 + SUP3 + SUP8 + " and CO" + SUB2), [SUP2 + SUP3 + SUP8, SUB2])
        self.assertEqual(f("m" + SUP2), [SUP2])
        self.assertEqual(f(CIRCLED2 + " " + ROMAN4 + " " + ARABIC3), [CIRCLED2, ROMAN4, ARABIC3])
        self.assertEqual(f("plain ascii 12"), [])
        self.assertEqual(f("naïve café 5"), [])
        self.assertEqual(f(chr(0xFF11) + chr(0xFF12)), [])                    # a fullwidth digit is the same digit: the ASCII reading handles it

    def test_a_sentence_with_a_number_character_is_not_matched_by_a_span_that_writes_other_digits(self):
        fb = lambda s, sp: fnbf_gate.check_anchors(s, sp, "en")      # noqa: E731
        self.assertTrue(fb("The count was 10" + SUP8 + ".", "The count was 108."))
        self.assertEqual(fb("The count was 10" + SUP8 + ".", "The count was 10" + SUP8 + "."), [])
        self.assertTrue(fb("The area was 5 m" + SUP2 + " in all.", "The area was 5 m2 in all."))
        self.assertEqual(fb("The area was 5 m" + SUP2 + " in all.", "The area was 5 m" + SUP2 + " in all."), [])
        self.assertTrue(fb("The isotope is U" + SUP2 + SUP3 + SUP8 + ".", "The isotope is U238."))
        self.assertEqual(fb("The isotope is U" + SUP2 + SUP3 + SUP8 + ".", "The isotope is U" + SUP2 + SUP3 + SUP8 + "."), [])
        self.assertTrue(fb("John" + SUP2 + " spoke.", "John2 spoke."))
        self.assertTrue(fb("The gas is CO" + SUB2 + ".", "The gas is CO2."))
        self.assertTrue(fb("There were " + ARABIC3 + " members.", "There were 3 members."))
        self.assertEqual(fb("There were " + ARABIC3 + " members.", "There were " + ARABIC3 + " members."), [])

    def test_a_token_matches_only_as_a_whole(self):
        fb = lambda s, sp: fnbf_gate.check_anchors(s, sp, "en")      # noqa: E731
        self.assertTrue(fb("The share was " + HALF + " of it.", "The share was 2" + HALF + " of it."))       # not inside 2½
        self.assertTrue(fb("The share was " + HALF + " of it.", "The share was " + HALF + SUP2 + " of it."))
        self.assertTrue(fb("The share was " + SUP2 + " of it.", "The share was 2024" + SUP2 + " of it."))
        self.assertTrue(fb("The ratio was 1/2 of it.", "The ratio was 21/25 of it."))                         # ASCII numbers keep their own rule
        self.assertEqual(fb("The share was " + HALF + " of it.", "The share was " + HALF + " of it."), [])

    def test_a_quoted_number_character_is_compared_as_written(self):
        sentence = 'The report said "1' + HALF + ' million" were gone.'
        self.assertEqual(fnbf_gate.check_anchors(sentence, 'The report said "1' + HALF + ' million" were gone.', "en"), [])
        self.assertTrue(fnbf_gate.check_anchors(sentence, 'The report said "1.5 million" were gone.', "en"))
        self.assertEqual(fnbf_gate.extract_anchors(sentence, "en")["quotes"], ["1" + HALF + " million"])

    def test_a_sentence_made_to_overflow_is_judged_and_never_crashes(self):
        tmp, st, eng, sids = make_run({"https://a.example/x": PAD * 3})
        with tmp:
            for sentence in ("9" * 5000 + HALF + " dollars were lost.", SUP2 * 100000 + ".", "1" + "9" * 400 + HALF + " " + ROMAN4 * 3000 + ".",
                             "The count was " + "9" * 5000 + "." + SUP8 * 5000):
                with self.subTest(sentence=sentence[:20]):
                    res = fnbf_gate.run_gate(st, sentence)["sentences"][0]
                    self.assertIn(res["label"], ("UNSUPPORTED", "NON-FACTUAL"))

    def test_an_uncited_sentence_with_a_fraction_needs_a_citation(self):
        tmp, st, eng, sids = make_run({"https://a.example/x": PAD * 3})
        with tmp:
            for sentence in ("The share was " + HALF + " of the fund.", "Turnover reached 10" + SUP8 + " euros last year.",
                             "The fund had " + CIRCLED2 + " members."):
                with self.subTest(sentence=sentence):
                    res = fnbf_gate.run_gate(st, sentence)["sentences"][0]
                    self.assertEqual(res["label"], "UNSUPPORTED", res)
                    self.assertEqual(res["gate"], "G2")
                    self.assertTrue(res["checked"])

    def test_a_cited_fraction_has_to_be_in_the_span(self):
        tmp, st, eng, sids = make_run({"https://a.example/x": "The share was " + QUARTER + " of the fund at the end of the year. " + PAD,
                                        "https://b.example/y": "The share was " + HALF + " of the fund at the end of the year. " + PAD})
        with tmp:
            sx, sy = sids["https://a.example/x"], sids["https://b.example/y"]
            ex = eng.add_evidence(sx, "c", "The share was " + QUARTER + " of the fund at the end of the year.", "Q1")
            ey = eng.add_evidence(sy, "c", "The share was " + HALF + " of the fund at the end of the year.", "Q1")
            bad = fnbf_gate.run_gate(st, f"The share was {HALF} of the fund at the end of the year. [{sx}:{ex['id']}]")["sentences"][0]
            self.assertEqual(bad["label"], "UNSUPPORTED")
            self.assertEqual(bad["gate"], "G5")
            self.assertIn("number", bad["reason"])
            good = fnbf_gate.run_gate(st, f"The share was {HALF} of the fund at the end of the year. [{sy}:{ey['id']}]")["sentences"][0]
            self.assertIn(good["label"], ("SUPPORTED-BY-SPAN", "SINGLE-SOURCE"), good)

    def test_a_superscript_is_not_dropped_from_the_claim(self):
        tmp, st, eng, sids = make_run({"https://a.example/x": "Turnover reached 10 euros in the last year of the harbour fund. " + PAD})
        with tmp:
            sid = sids["https://a.example/x"]
            e = eng.add_evidence(sid, "c", "Turnover reached 10 euros in the last year", "Q1")
            res = fnbf_gate.run_gate(st, f"Turnover reached 10{SUP8} euros in the last year. [{sid}:{e['id']}]")["sentences"][0]
            self.assertEqual(res["label"], "UNSUPPORTED")
            self.assertEqual(res["gate"], "G5")

    def test_the_quote_check_still_keeps_a_superscript_apart_from_a_digit(self):
        self.assertNotEqual(cs.normalize("1" + chr(0xB2)), cs.normalize("12"))
        self.assertIsNone(cs.find_verbatim("the area was 12 acres", "area was 1" + chr(0xB2) + " acres"))


class StrictUntaggedTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.st, self.eng, self.sids = make_run({"https://a.example/x": PAD * 3})
        self.addCleanup(self.tmp.cleanup)

    def run_one(self, sentence, **kw):
        return fnbf_gate.run_gate(self.st, sentence, **kw)["sentences"][0]

    def test_a_short_declarative_sentence_is_unsupported_under_the_strict_switch(self):
        # "Prices" is a generic subject, not a name: nothing but the strict switch makes this two-word sentence factual
        res = self.run_one("Prices fell.", strict_untagged=True)
        self.assertEqual((res["label"], res["gate"], res["checked"]), ("UNSUPPORTED", "G2", True))
        res = self.run_one("Prices fell.")
        self.assertEqual((res["label"], res["checked"]), ("NON-FACTUAL", False))
        self.assertEqual(res["reason"], "too short to be a claim")
        for strict in (False, True):                                          # a short sentence that starts with a name is factual either way
            self.assertEqual(self.run_one("Inflation fell.", strict_untagged=strict)["label"], "UNSUPPORTED")

    def test_questions_tags_and_abstentions_keep_their_treatment_under_the_strict_switch(self):
        for sentence, reason in (("Why?", "question"), ("Is it?", "question"),
                                 ("[opinion] Bad idea.", "tagged opinion"),
                                 ("Not found in the fetched sources.", "abstention line")):
            with self.subTest(sentence=sentence):
                res = self.run_one(sentence, strict_untagged=True)
                self.assertEqual(res["label"], "NON-FACTUAL", res)
                self.assertEqual(res["reason"], reason)
                self.assertFalse(res["checked"])

    def test_quotes_and_brackets_around_a_sentence_do_not_change_how_it_is_read_under_the_strict_switch(self):
        for sentence in ('"Why?"', "(Is it?)", "[Why?]", "“Is it?”"):
            with self.subTest(sentence=sentence):
                res = self.run_one(sentence, strict_untagged=True)
                self.assertEqual((res["label"], res["reason"], res["checked"]), ("NON-FACTUAL", "question", False))
        for sentence in ('"Prices fell."', "(Prices fell.)", "[Prices fell.]", "“Prices fell.”"):
            with self.subTest(sentence=sentence):
                res = self.run_one(sentence, strict_untagged=True)
                self.assertEqual((res["label"], res["gate"], res["checked"]), ("UNSUPPORTED", "G2", True))
                res = self.run_one(sentence)
                self.assertEqual((res["label"], res["reason"]), ("NON-FACTUAL", "too short to be a claim"))

    def test_a_cited_short_sentence_is_unchanged(self):
        sid = self.sids["https://a.example/x"]
        e = self.eng.add_evidence(sid, "c", "The harbour council met on a cold morning", "Q1")
        for strict in (False, True):
            res = self.run_one(f"Council met. [{sid}:{e['id']}]", strict_untagged=strict)
            self.assertNotEqual(res["label"], "NON-FACTUAL")


class OriginCountTests(unittest.TestCase):
    TEXT_A = "Alpha rocket launched from northern pad with five boosters carrying weather instruments into orbit this week. "
    TEXT_B = "Beta orchard harvested three thousand crates of winter apples across coastal valleys this autumn season. "
    CLAIM = "Beta orchard revenue was 10 million dollars in 2024."

    def test_a_publisher_and_a_copy_of_its_other_page_on_another_site_are_one_origin_for_the_gate(self):
        tmp, st, eng, sids = make_run({"https://bbc.example/story-a": self.TEXT_A * 4,
                                       "https://bbc.example/story-b": self.TEXT_B * 4 + self.CLAIM,
                                       "https://blog.example/copy-a": self.TEXT_A * 4 + self.CLAIM})
        with tmp:
            clusters = {m: c["id"] for c in st.clusters() for m in c["members"]}
            sb, sblog = sids["https://bbc.example/story-b"], sids["https://blog.example/copy-a"]
            self.assertNotEqual(clusters[sb], clusters[sblog])                 # clusters.json is unchanged: two clusters, two publishers
            e1 = eng.add_evidence(sb, "c", self.CLAIM, "Q1")
            e2 = eng.add_evidence(sblog, "c", self.CLAIM, "Q1")
            res = fnbf_gate.run_gate(st, f"{self.CLAIM} [{sb}:{e1['id']}] [{sblog}:{e2['id']}]")["sentences"][0]
            self.assertEqual(res["label"], "SINGLE-SOURCE")
            gaps = eng.gap_report()
            self.assertEqual(gaps["subquestions"][0]["covered"], False)         # the gate and the coverage report agree

    def test_a_third_outlet_makes_two_origins(self):
        tmp, st, eng, sids = make_run({"https://bbc.example/story-a": self.TEXT_A * 4,
                                       "https://bbc.example/story-b": self.TEXT_B * 4 + self.CLAIM,
                                       "https://blog.example/copy-a": self.TEXT_A * 4 + self.CLAIM,
                                       "https://other.example/own": "Quite another report: the orchard cooperative said " + self.CLAIM + " It was a good year. " * 8})
        with tmp:
            sb, so = sids["https://bbc.example/story-b"], sids["https://other.example/own"]
            e1 = eng.add_evidence(sb, "c", self.CLAIM, "Q1")
            e2 = eng.add_evidence(so, "c", self.CLAIM, "Q1")
            res = fnbf_gate.run_gate(st, f"{self.CLAIM} [{sb}:{e1['id']}] [{so}:{e2['id']}]")["sentences"][0]
            self.assertEqual(res["label"], "SUPPORTED-BY-SPAN", res)


class QuoteJoinerTests(unittest.TestCase):
    EM, EN = chr(0x2014), chr(0x2013)

    def test_a_quote_may_begin_or_end_beside_an_em_dash_or_an_en_dash(self):
        text = f"He went{self.EM}and left the house quietly{self.EN}then came back."
        self.assertIsNotNone(cs.find_verbatim(text, "and left the house quietly"))
        self.assertIsNotNone(cs.find_verbatim(text, f"{self.EM}and left"))
        self.assertIsNotNone(cs.find_verbatim(text, "then came back."))
        self.assertIsNotNone(cs.find_verbatim(text, f"quietly{self.EN}"))
        self.assertEqual(cs.span_cut_inside_word(text, "and left the house quietly"), "")

    def test_every_look_alike_of_an_apostrophe_or_a_hyphen_still_joins_two_words(self):
        for ch in ("'", chr(0x2019), chr(0x2018), chr(0x02BC), chr(0xFF07), chr(0xB4), "-", chr(0x2010), chr(0x2011), chr(0x2012), chr(0x2212), chr(0xFF0D)):
            with self.subTest(char=hex(ord(ch))):
                text = f"They did{ch}nt panic, the well{ch}known effect said so."
                self.assertIsNone(cs.find_verbatim(text, "nt panic, the"))                    # begins inside the word
                self.assertIsNone(cs.find_verbatim(text, f"They did{ch}"))                     # ends with the joiner
                self.assertIsNone(cs.find_verbatim(text, f"{ch}nt panic"))                     # begins with the joiner
                self.assertIsNotNone(cs.find_verbatim(text, f"They did{ch}nt panic"))          # the whole word is fine
                self.assertEqual(cs.span_cut_inside_word(text, "nt panic, the"), "start")


if __name__ == "__main__":
    unittest.main()
