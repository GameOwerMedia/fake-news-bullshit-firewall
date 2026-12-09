import unittest

import helpers  # noqa: F401  (sys.path)
from helpers import claim, sample

import fnbf_schema as S


def errs_with(mutator):
    rep = sample()
    mutator(rep)
    return S.validate(rep)


class SchemaTests(unittest.TestCase):
    def test_sample_is_valid(self):
        self.assertEqual(S.validate(sample()), [])

    def test_template_shape_is_valid_once_filled(self):
        rep = S.new_report("A title", "https://example.com/a")
        rep["claims"].append(S.new_claim("C1", "Something checkable."))
        self.assertEqual(S.validate(rep), [])  # UNVERIFIABLE / LOW needs nothing else

    def test_opinion_cannot_be_judged(self):
        e = errs_with(lambda r: claim(r, "C5").update(verdict="FALSE"))
        self.assertTrue(any("not false" in x or "NOT_A_CLAIM" in x for x in e), e)

    def test_fact_cannot_be_not_a_claim(self):
        e = errs_with(lambda r: claim(r, "C2").update(verdict="NOT_A_CLAIM"))
        self.assertTrue(any("FACT claim cannot be NOT_A_CLAIM" in x for x in e), e)

    def test_ai_generation_is_not_a_verdict(self):
        e = errs_with(lambda r: claim(r, "C4").update(verdict="AI_GENERATED"))
        self.assertTrue(any("never a verdict" in x for x in e), e)

    def test_ai_signal_carries_no_verdict(self):
        e = errs_with(lambda r: claim(r, "C4")["ai_signals"][0].update(verdict="FAKE"))
        self.assertTrue(any("carry no verdict" in x for x in e), e)

    def test_decisive_verdict_needs_evidence_and_rationale(self):
        def m(r):
            c = claim(r, "C2")
            c["evidence"] = []
            c["rationale"] = ""
        e = errs_with(m)
        self.assertTrue(any("needs at least one evidence" in x for x in e), e)
        self.assertTrue(any("needs a rationale" in x for x in e), e)

    def test_high_confidence_needs_primary_or_two_origins(self):
        def m(r):
            c = claim(r, "C2")
            c["evidence"][0]["source_type"] = "SECONDARY"
        e = errs_with(m)
        self.assertTrue(any("HIGH confidence needs" in x for x in e), e)

        def m2(r):
            c = claim(r, "C2")
            c["evidence"][0]["source_type"] = "SECONDARY"
            c["evidence"].append(dict(c["evidence"][0], url="https://example.net/other", publisher="Other Outlet"))
        self.assertEqual(errs_with(m2), [])

    def test_same_publisher_counts_once(self):
        ev = [{"publisher": "Wire", "url": "https://example.com/1"}, {"publisher": "Wire", "url": "https://example.com/2"}]
        self.assertEqual(S.independent_origins(ev), 1)
        ev[1]["origin"] = "Other"
        self.assertEqual(S.independent_origins(ev), 2)

    def test_unverifiable_is_never_high(self):
        e = errs_with(lambda r: claim(r, "C2").update(verdict="UNVERIFIABLE"))
        self.assertTrue(any("contradictory" in x for x in e), e)

    def test_only_public_http_urls(self):
        for bad in ("file:///etc/passwd", "javascript:alert(1)", "https://user:pw@example/x", "example.com/x"):
            e = errs_with(lambda r, b=bad: claim(r, "C2")["evidence"][0].update(url=b))
            self.assertTrue(any("http(s)" in x for x in e), (bad, e))

    def test_dates_must_be_real(self):
        e = errs_with(lambda r: claim(r, "C2")["evidence"][0].update(accessed="2026-02-31"))
        self.assertTrue(any("accessed" in x for x in e), e)

    def test_duplicate_ids_and_unknown_codes(self):
        e = errs_with(lambda r: claim(r, "C2").update(id="C1"))
        self.assertTrue(any("duplicated" in x for x in e), e)
        e = errs_with(lambda r: claim(r, "C2").update(manipulation=["MADE_UP"]))
        self.assertTrue(any("known codes" in x for x in e), e)

    def test_not_an_object(self):
        self.assertTrue(S.validate([]))
        self.assertTrue(S.validate({"schema_version": "nope", "claims": []}))

    def test_fact_checker_ifcn_values(self):
        e = errs_with(lambda r: claim(r, "C4")["fact_checkers"][0].update(ifcn_signatory=True))
        self.assertTrue(any("ifcn_signatory" in x for x in e), e)



class DraftStateTests(unittest.TestCase):
    def test_unchecked_is_a_draft_state(self):
        rep = S.new_report("t", "https://example.com/t")
        rep["claims"].append(S.new_claim("C1", "Something checkable."))
        self.assertEqual(rep["claims"][0]["verdict"], "UNCHECKED")
        self.assertEqual(S.validate(rep), [])
        self.assertTrue(any("draft state" in x for x in S.validate(rep, final=True)))

    def test_unchecked_must_be_low_confidence(self):
        rep = S.new_report("t", "https://example.com/t")
        c = S.new_claim("C1", "x")
        c["confidence"] = "MEDIUM"
        rep["claims"].append(c)
        self.assertTrue(any("must be LOW" in x for x in S.validate(rep)))

    def test_opinions_are_never_unchecked(self):
        rep = S.new_report("t", "https://example.com/t")
        c = S.new_claim("C1", "I think so", "OPINION")
        c["verdict"] = "UNCHECKED"
        rep["claims"].append(c)
        self.assertTrue(S.validate(rep))


if __name__ == "__main__":
    unittest.main()
