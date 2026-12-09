"""Speaker kinds: public figures are judged, private persons' quotes are context only. Offline."""
import unittest

import helpers  # noqa: F401
import fnbf_check as C
import fnbf_claims as K
import fnbf_evidence as E
import fnbf_render as R
import fnbf_schema as S


class SpeakerKindTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(K.speaker_kind("Mayor John Doe"), "public")
        self.assertEqual(K.speaker_kind("Ministry of Health"), "public")
        self.assertEqual(K.speaker_kind("Yurii", '"Come with me," Yurii says.'), "private")
        self.assertEqual(K.speaker_kind("Anna Nowak", '"It fell," said Anna Nowak, a local resident.'), "private")
        self.assertEqual(K.speaker_kind("Anna Nowak", '"It fell," said Anna Nowak.'), "unknown")

    def test_private_quotes_are_context_below_public(self):
        paras = ['"She was an incredibly brave woman," Yurii says.',
                 'President Jan Example said "we have sent 300 rescuers to the village" on Monday.',
                 '"We will rebuild every house by 2028," said Anna Nowak.',
                 "The council approved 4.2 million for the new bridge in 2026, according to the budget office."]
        claims, _ = C.select_claims("", paras, max_claims=10)
        by = {c["attribution"]["speaker"]: c for c in claims if c["claim_type"] == "QUOTE"}
        yurii, pres, anna = by["Yurii"], by["President Jan Example"], by["Anna Nowak"]
        self.assertTrue(yurii["context_only"])
        self.assertEqual((yurii["verdict"], yurii["centrality"]), ("NOT_A_CLAIM", 1))
        self.assertEqual(pres["verdict"], "UNCHECKED")
        self.assertEqual(pres["attribution"]["speaker_kind"], "public")
        self.assertGreater(pres["extraction"]["score"], anna["extraction"]["score"])
        self.assertGreater(anna["extraction"]["score"], yurii["extraction"]["score"])
        rep = S.new_report("t", "https://news.example.com/a")
        rep["claims"] = claims
        self.assertEqual(S.validate(rep), [])
        lv = R.level(rep)
        self.assertEqual(lv["fact_claims"], len([c for c in claims if S.is_judged(c)]))
        self.assertIn("context only", R.render_markdown(rep))

    def test_context_quote_cap(self):
        paras = [f'"We saw the building fall number {i} times," Witness{i} said, a local resident.' for i in range(10)]
        paras.append("The council approved 4.2 million for the new bridge in 2026, according to the budget office.")
        claims, _ = C.select_claims("", paras, max_claims=12)
        self.assertLessEqual(sum(1 for c in claims if c.get("context_only")), 2)


class WikidataSpeakerTests(unittest.TestCase):
    def claim(self):
        c = S.new_claim("C1", 'Anna Nowak said "we will rebuild every house by 2028".', "QUOTE")
        c["quote"] = "we will rebuild every house by 2028"
        c["attribution"] = {"speaker": "Anna Nowak", "speaker_kind": "unknown", "resolved": True}
        return c

    def test_public_description_upgrades(self):
        c = self.claim()
        E._speaker_from_wikidata(c, {"wikidata": 1}, [{"provider": "wikidata", "snippet": "Polish politician (born 1970)"}])
        self.assertEqual(c["attribution"]["speaker_kind"], "public")
        self.assertFalse(c.get("context_only"))

    def test_no_entity_makes_context(self):
        c = self.claim()
        E._speaker_from_wikidata(c, {"wikidata": 0}, [])
        self.assertTrue(c["context_only"])
        self.assertEqual(c["verdict"], "NOT_A_CLAIM")

    def test_not_queried_changes_nothing(self):
        c = self.claim()
        E._speaker_from_wikidata(c, {}, [])
        self.assertEqual(c["attribution"]["speaker_kind"], "unknown")

    def test_eurostat_current_dataset(self):
        pick = E._eurostat_pick({"text": "Inflation in Poland reached 2.9% in October."})
        self.assertEqual(pick[0], "prc_hicp_minr")
        self.assertEqual(pick[1]["coicop18"], "TOTAL")
        self.assertNotIn("prc_hicp_manr", [x[1] for x in E.EUROSTAT])

    def test_eurostat_latest_published_value(self):
        j = {"label": "HICP", "updated": "2026-12-01", "value": {"0": 3.1, "1": 2.9},
             "dimension": {"time": {"category": {"index": {"2026-09": 0, "2026-10": 1, "2026-11": 2}, "label": {}}}}}
        h = E._eurostat_parse(j, {"text": "Inflation in Poland reached 2.9% in October."}, {})
        self.assertIn("latest 2026-10 = 2.9", h[0]["snippet"])


if __name__ == "__main__":
    unittest.main()
