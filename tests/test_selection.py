"""Phase 2 claim selection: attributed quotes, filler, duplicates, checkworthiness. Offline."""
import unittest

import helpers  # noqa: F401
import fnbf_check as C
import fnbf_claims as K
import fnbf_schema as S


class AttributionTests(unittest.TestCase):
    def test_speaker_before_and_after(self):
        a = K.attribution('Mayor John Doe said "we will not close any school this year" on Monday.')
        self.assertEqual((a["speaker"], a["verb"], a["resolved"]), ("Mayor John Doe", "said", True))
        a = K.attribution('"She was an incredibly brave woman," Yurii says.')
        self.assertEqual((a["quote"], a["speaker"]), ("She was an incredibly brave woman", "Yurii"))

    def test_according_to_and_polish(self):
        a = K.attribution('According to President Zelensky, "the strike killed 72 civilians in one place".')
        self.assertEqual(a["speaker"], "President Zelensky")
        a = K.attribution('Premier Donald Tusk powiedział: "nie będzie podwyżek podatków w 2026 roku".')
        self.assertEqual((a["speaker"], a["verb"]), ("Premier Donald Tusk", "powiedział"))

    def test_pronoun_is_unresolved_and_no_verb_is_no_attribution(self):
        a = K.attribution('He said "this is not true at all".')
        self.assertEqual((a["speaker"], a["resolved"]), ("", False))
        self.assertIsNone(K.attribution('The banner read "no war in our name" in large letters.'))
        self.assertIsNone(K.attribution("Nothing quoted here, the minister said."))
        self.assertIsNone(K.attribution('He said "no".'))  # too short to check


class FillerAndDuplicates(unittest.TestCase):
    def test_filler(self):
        for s in ("Sign up for our morning newsletter and get the news first.", "Read more: the full story here today.",
                  "Image caption, Rescuers at the scene of the attack", "Czytaj także: co dalej z ustawą o mediach publicznych"):
            self.assertTrue(K.is_filler(s), s)
        self.assertFalse(K.is_filler("The council approved 4.2 million for the new bridge in 2026."))

    def test_near_duplicate(self):
        self.assertTrue(K.near_duplicate("Russian bombs killed at least 72 people in Komyshuvakha",
                                         "At least 72 people were killed by Russian bombs in Komyshuvakha."))
        self.assertFalse(K.near_duplicate("The bridge will cost 4 million", "The school will close next year"))


class RankingTests(unittest.TestCase):
    def test_checkworthy_beats_narrative(self):
        hard = K.candidate("Official data show unemployment rose to 6.2% in October 2026, the highest since 2021.", 1)
        soft = K.candidate("People gathered near the market and waited for news from relatives.", 2)
        self.assertGreater(K.checkworthiness(hard, 5)[0], K.checkworthiness(soft, 5)[0])
        self.assertIn("superlative", K.checkworthiness(hard, 5)[1])

    def test_selection(self):
        paras = [
            "Sign up for our newsletter to get the latest stories every morning.",
            'Mayor John Doe said "we will not close any school this year" during the council meeting on 3 March 2026.',
            "The council approved 4.2 million for the new bridge, up 300% from last year, according to the budget office.",
            "The council approved 4.2 million for the new bridge, up 300% from last year, the budget office said.",
            "People talked about it at the market and in the street for a while.",
            "I think this is the best decision the council has taken in a decade.",
            '"It was a beautiful day for all of us," a resident said.',
        ]
        claims, _ = C.select_claims("Council votes on bridge budget", paras, max_claims=10)
        texts = [c["text"] for c in claims]
        self.assertFalse(any("newsletter" in t for t in texts))
        self.assertEqual(sum("4.2 million" in t for t in texts), 1, "near-duplicate kept once")
        self.assertFalse(any("market" in t for t in texts), "weak narrative dropped")
        quotes = [c for c in claims if c["claim_type"] == "QUOTE"]
        self.assertEqual(len(quotes), 2)
        named = next(c for c in quotes if "Mayor" in c["text"])
        self.assertEqual((named["quote"], named["attribution"]["speaker"], named["verdict"]),
                         ("we will not close any school this year", "Mayor John Doe", "UNCHECKED"))
        anon = next(c for c in quotes if "resident" in c["text"])
        self.assertLessEqual(anon["centrality"], 2)
        self.assertGreater(named["extraction"]["score"], anon["extraction"]["score"])
        self.assertEqual(C.select_claims.last_dropped["filler"], 1)
        self.assertEqual(C.select_claims.last_dropped["duplicate"], 1)
        rep = S.new_report("t", "https://news.example.com/a")
        rep["claims"] = claims
        self.assertEqual(S.validate(rep), [])

    def test_quotes_are_capped(self):
        paras = [f'"We saw the building fall number {i} times," witness Anna Nowak{i} said.' for i in range(12)]
        paras.append("The council approved 4.2 million for the new bridge in 2026, according to the budget office.")
        claims, _ = C.select_claims("", paras, max_claims=6)
        self.assertLessEqual(sum(c["claim_type"] == "QUOTE" for c in claims), 5)
        self.assertTrue(any(c["claim_type"] == "FACT" for c in claims))


class QuoteSchemaTests(unittest.TestCase):
    def test_quote_rules(self):
        c = S.new_claim("C1", 'X said "a b c"', "QUOTE")
        rep = S.new_report("t", "")
        rep["claims"] = [c]
        self.assertTrue(any("needs the quoted words" in e for e in S.validate(rep)))
        c["quote"] = "a b c"
        self.assertEqual(S.validate(rep), [])
        c["verdict"] = "NOT_A_CLAIM"
        self.assertTrue(S.validate(rep))
        c["verdict"] = "UNCHECKED"
        c["attribution"] = {"status": "MADE_UP"}
        self.assertTrue(any("attribution.status" in e for e in S.validate(rep)))


if __name__ == "__main__":
    unittest.main()
