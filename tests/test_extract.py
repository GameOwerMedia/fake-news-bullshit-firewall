import unittest
from unittest import mock

import fixtures as X
import fnbf_extract as E
from fnbf_fetch import decode_body


class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.p = E.extract(X.article_html(), "https://news.example.com/council-bridge")

    def test_metadata(self):
        p = self.p
        self.assertEqual(p["title"], "Council votes on bridge budget")  # the site suffix is removed
        self.assertEqual(p["author"], "Jane Roe")
        self.assertEqual(p["published"], "2026-03-04")
        self.assertEqual(p["site"], "Example Daily")
        self.assertEqual(p["language"], "en")
        self.assertEqual(p["canonical"], "https://news.example.com/council-bridge")

    def test_text_is_the_article_without_boilerplate(self):
        t = self.p["text"]
        self.assertIn("we will not close any school", t)
        self.assertIn("4.2 million", t)
        for junk in ("Related stories", "Another story", "We use cookies", "Copyright Example Daily", "World"):
            self.assertNotIn(junk, t)
        self.assertEqual(len(self.p["paragraphs"]), len(X.BODY))

    def test_page_without_article_tag(self):
        html = ("<html><body><div id='top'><a href='/'>Home</a></div><div class='post-content'>"
                + "".join(f"<p>{x}</p>" for x in X.BODY) + "</div><div class='comments'><p>Great article, thanks for sharing it everyone.</p></div></body></html>")
        p = E.extract(html)
        self.assertIn("4.2 million", p["text"])
        self.assertNotIn("Great article", p["text"])

    def test_link_heavy_blocks_are_dropped(self):
        links = "<p>" + " ".join(f"<a href='/{i}'>headline number {i} here</a>" for i in range(8)) + "</p>"
        p = E.extract(X.article_html(extra_body="") .replace("</article>", links + "</article>"))
        self.assertNotIn("headline number", p["text"])

    def test_jsonld_fallbacks_when_meta_is_missing(self):
        html = ('<html><head><script type="application/ld+json">' + X.JSONLD + "</script></head><body><article>"
                + "".join(f"<p>{x}</p>" for x in X.BODY) + "</article></body></html>")
        p = E.extract(html)
        self.assertEqual((p["title"], p["author"], p["published"], p["site"]),
                         ("Council votes on bridge budget", "Jane Roe", "2026-03-04", "Example Daily"))

    def test_free_to_read_flag(self):
        ld = '{"@type": "NewsArticle", "isAccessibleForFree": "False", "headline": "x"}'
        p = E.extract('<html><head><script type="application/ld+json">' + ld + "</script></head><body><p>short</p></body></html>")
        self.assertIs(p["free_to_read"], False)
        self.assertTrue(p["signals"])

    def test_malformed_markup_does_not_crash(self):
        p = E.extract("<html><body><p>unclosed <b>bold <div></p></span><p>second paragraph with enough words to count</body>")
        self.assertIsInstance(p["text"], str)
        self.assertEqual(E.extract("")["chars"], 0)

    def test_hidden_and_script_content_is_dropped(self):
        html = X.article_html().replace("<article>", "<article><p style='display:none'>hidden trap text with enough words in it</p><script>var x='script text here';</script>")
        t = E.extract(html)["text"]
        self.assertNotIn("hidden trap", t)
        self.assertNotIn("script text", t)

    def test_charset_decoding(self):
        raw = "<html><head><meta charset='windows-1250'></head><body>Zażółć gęślą jaźń</body></html>".encode("cp1250")
        self.assertIn("Zażółć gęślą jaźń", decode_body(raw, "text/html"))
        raw2 = "Zażółć".encode("iso-8859-2")
        self.assertEqual(decode_body(raw2, "text/html; charset=iso-8859-2"), "Zażółć")

    def test_deeply_nested_jsonld_author_does_not_recurse(self):
        depth = 600
        ld = '{"@type":"NewsArticle","headline":"Nested","author":' + ("[" * depth) + '{"name":"Jane Roe"}' + ("]" * depth) + "}"
        html = f'<html><head><script type="application/ld+json">{ld}</script></head><body><p>Some text here.</p></body></html>'
        p = E.extract(html)
        self.assertEqual(p["author"], "Jane Roe")

    def test_end_tags_past_max_nodes_do_not_close_ancestors(self):
        filler = "<span></span>" * 15
        html = (
            "<html><body><article><p>Real article paragraph with enough words to score well here.</p></article>"
            "<div style='display:none'>" + filler + "<div></div>"
            "<p>Hidden text that must remain inside the dropped container and never leak out.</p>"
            "</div></body></html>"
        )
        with mock.patch.object(E, "MAX_NODES", 20):
            p = E.extract(html)
        self.assertNotIn("Hidden text", p["text"])


if __name__ == "__main__":
    unittest.main()
