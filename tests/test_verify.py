import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

import fnbf_verify as V

SPEECH = ("We will not raise the budget this year. However, if revenue falls by 10%, we will reconsider "
          "every line of it. Nobody should read the first sentence alone.")


class QuoteTests(unittest.TestCase):
    def status(self, q, text=SPEECH):
        return V.quote_check(q, text)["status"]

    def test_exact_and_style_variants(self):
        self.assertEqual(self.status("We will not raise the budget this year"), "EXACT")
        self.assertEqual(self.status("\u201cWe will not  raise the budget this year.\u201d"), "EXACT")
        self.assertEqual(self.status("we will NOT raise the budget this year"), "NORMALIZED")

    def test_ellipsis_fragments_in_order(self):
        self.assertEqual(self.status("We will not raise the budget [...] we will reconsider every line of it"), "EXACT")
        r = V.quote_check("we will reconsider every line of it ... We will not raise the budget", SPEECH)
        self.assertFalse(r["ordered"])

    def test_near_and_not_found(self):
        self.assertEqual(self.status("We will not raise the budget in this year"), "NEAR")
        self.assertEqual(self.status("Taxes will triple tomorrow"), "NOT_FOUND")
        self.assertEqual(self.status("anything", ""), "NOT_FOUND")

    def test_context_window_is_returned(self):
        r = V.quote_check("We will not raise the budget this year", SPEECH)
        self.assertIn("However, if revenue falls", r["context"])  # what follows the quote: read it

    def test_partial(self):
        self.assertEqual(self.status("We will not raise the budget this year ... and taxes will triple"), "PARTIAL")


class IndependenceTests(unittest.TestCase):
    def test_wire_copies_are_one_origin(self):
        wire = "NEW YORK /PRNewswire/ -- Acme today announced Widget 2, which cuts render time by 54%."
        a = V.Source("https://alpha.example.com/a", text=wire + " Alpha text.")
        b = V.Source("https://beta.example.org/b", text=wire + " Beta text.")
        c = V.Source("https://gamma.example.net/c", text="Independent measurement: render time fell 31%, not 54%.")
        r = V.check("Widget 2 cuts render time by 54%", [a, b, c])
        self.assertEqual(r["independent_origins"], 2)
        self.assertEqual(r["independent_supporting"], 1)
        self.assertTrue(r["support"][2]["verdict"].endswith("?contradiction"))

    def test_units_and_urls(self):
        self.assertTrue(V.same_number(V.numbers("14T")[0], V.numbers("14 trillion")[0]))
        self.assertEqual(V.canonical("https://m.example.com/a/?utm_source=x&id=3#f"), "https://example.com/a?id=3")

    def test_non_public_urls_are_refused(self):
        for u in ("http://127.0.0.1/x", "file:///etc/passwd", "https://u:p@example/", "http://intranet/x"):
            self.assertTrue(V.safe_public(u), u)

    def test_blocklist_gate(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "b.json"
            f.write_text('{"hosts": ["bad.example"]}', encoding="utf-8")
            old = os.environ.get("FNBF_BLOCKLIST")
            os.environ["FNBF_BLOCKLIST"] = str(f)
            try:
                gate = V._ban_gate()
                self.assertTrue(gate("https://sub.bad.example/x"))
                self.assertIsNone(gate("https://good.example/x"))
                os.environ["FNBF_BLOCKLIST"] = str(Path(d) / "missing.json")
                self.assertTrue(V._ban_gate()("https://good.example/x"))  # unreadable gate refuses, not skips
            finally:
                if old is None:
                    os.environ.pop("FNBF_BLOCKLIST", None)
                else:
                    os.environ["FNBF_BLOCKLIST"] = old

    def test_selftest(self):
        self.assertEqual(V.selftest(), 0)


if __name__ == "__main__":
    unittest.main()
