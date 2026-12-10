"""Text that came from a page is data: it must not become markup in report.md (audit S4).

The fixture is a page whose text carries a tracking pixel, raw HTML, a script link, a fake heading and a fake table
row. After `check` the markdown must hold none of it as live markup: no image, no tag, no link, no heading or row of
its own. The words stay readable, so the analyst still sees what the page said.
"""
import json
import re
import tempfile
import unittest
from pathlib import Path

import fixtures as X
import fnbf_check as C
import fnbf_render as R
import helpers

URL = "https://news.example.com/a"
PIXEL = "![x](http://tracker.example/p.png?leak=1)"
TAG = '<img src="http://tracker.example/q.png" onerror="alert(1)">'
TITLE = "![t](http://tracker.example/t.png?a=1) <script>alert(1)</script> # Injected heading"

PARAGRAPHS = [
    f'Mayor Jane Roe said "we will not close any school this year" {PIXEL} during the council meeting on 3 March 2026.',
    "The council approved 4.2 million for the new bridge, up 300% from last year, according to the budget office in 2026. "
    "&lt;img src=&quot;http://tracker.example/q.png&quot;&gt; &lt;a href=&quot;http://tracker.example/click&quot;&gt;details&lt;/a&gt;",
    "[click here](javascript:alert(1)) to read why the bridge costs 300% more than the 2025 budget showed, the audit says.",
    "A photo shared online shows the flooded main street, but it was first published in 2019 | fake | row |.",
    "The bridge will open to traffic by 2028 if the schedule holds, the council said on 3 March 2026.",
] + X.long_paragraphs(12)


def assert_inert(case: unittest.TestCase, md: str) -> None:
    case.assertNotIn("<", md, "no raw HTML tag may survive")
    case.assertNotRegex(md, r"(?<!\\)\[", "no unescaped bracket: no image, link or reference can form")
    case.assertNotRegex(md, r"(?<!\\)\]\(", "no link or image destination")
    case.assertNotRegex(md, r"(?m)^#{1,6} Injected", "text from a page must not form a heading")
    case.assertNotRegex(md, r"(?m)^\| .*fake \| row", "text from a page must not form a table row")
    case.assertNotRegex(md, r"(?i)\]\(\s*javascript:", "no script link")


class TrackingPixelFixtureTests(unittest.TestCase):
    def check(self):
        page = X.article_html(paragraphs=PARAGRAPHS)
        with tempfile.TemporaryDirectory() as td:
            out = C.run_check(url=URL, title=TITLE, home=Path(td), http_get=X.FakeNet(default=X.resp(body=page)))
            md = (out["folder"] / "report.md").read_text(encoding="utf-8")
            rep = json.loads((out["folder"] / "report.json").read_text(encoding="utf-8"))
        return out, md, rep

    def test_report_md_holds_no_live_markup_from_the_page(self):
        out, md, rep = self.check()
        self.assertEqual(out["status"], "OK")
        # the hostile text reached the report data (the fixture really exercises the path) ...
        self.assertIn("tracker.example", json.dumps(rep))
        # ... and the markdown shows it as text, not as an image, a tag or a link
        self.assertIn("tracker.example", md)
        assert_inert(self, md)

    def test_the_title_cannot_open_a_heading_or_a_tag(self):
        _out, md, _rep = self.check()
        for line in md.splitlines():
            if line.startswith("#"):
                self.assertRegex(line, r"^(# FNBF report: |## (Summary|Claims|Media|Level parts|Limitations)$|### C\d+: )", line)
        self.assertNotIn("<script", md)

    def test_render_of_a_report_json_edited_by_hand_is_inert_too(self):
        rep = helpers.sample()
        rep["claims"][0]["text"] = f"Plain claim {PIXEL} {TAG}\n# Injected heading\n| fake | row |"
        rep["claims"][0]["rationale"] = f"see [x](javascript:alert(1)) {TAG}"
        rep["claims"][0]["evidence"][0].update(title=f"{PIXEL} title", excerpt=TAG, url="javascript:alert(1)")
        rep["claims"][1]["evidence"][0]["url"] = "https://example.com/a`b(c)d>e"
        rep["subject"]["title"] = TITLE
        rep["scope_note"] = TAG
        rep["limitations"].append(PIXEL)
        md = R.render_markdown(rep, "en")
        # the report's own evidence labels "[PRIMARY / REFUTES]" are the only brackets the renderer writes
        stripped = re.sub(r"\[(?:PRIMARY|SECONDARY|TERTIARY|SOCIAL|[A-Z_]+) / [A-Z_]+\]", "", md)
        self.assertNotIn("<", md)
        self.assertNotRegex(stripped, r"(?<!\\)\[")
        self.assertNotRegex(md, r"(?<!\\)\]\(")
        self.assertNotRegex(md, r"(?m)^#{1,6} Injected")
        self.assertIn("address removed", md)                       # javascript: is not shown as an address
        self.assertIn("`https://example.com/a%60b%28c%29d%3Ee`", md)  # a hostile address is encoded inside its code span


class EscapeUnitTests(unittest.TestCase):
    def test_md(self):
        self.assertEqual(R._md(PIXEL), "!\\[x\\](`http://tracker.example/p.png?leak=1`)")
        self.assertEqual(R._md("<b>x</b> & a < b"), "&lt;b&gt;x&lt;/b&gt; & a &lt; b")
        self.assertEqual(R._md("&lt; stays visible as typed"), "&amp;lt; stays visible as typed")
        self.assertEqual(R._md("a\r\nb" + chr(0x2028) + "c\td"), "a  b c d")
        self.assertEqual(R._md("x\\[y"), "x\\\\\\[y")       # a backslash before punctuation cannot cancel our escape
        self.assertEqual(R._md("`code`"), "\\`code\\`")
        self.assertEqual(R._md(None), "")
        self.assertEqual(R._md("evil" + chr(0x202E) + "exe"), "evilexe")  # bidirectional override dropped

    def test_cell_escapes_the_pipe(self):
        self.assertEqual(R._cell("a | b\nc"), "a \\| b c")

    def test_url(self):
        self.assertEqual(R._url("https://example.com/a?b=1"), "`https://example.com/a?b=1`")
        for bad in ("javascript:alert(1)", "data:text/html,x", "file:///etc/passwd", "ftp://example.com/x", "", None, "//example.com/x"):
            self.assertIn("address removed", R._url(bad), bad)
        self.assertNotIn("`", R._url("https://example.com/`x`")[1:-1])
        self.assertEqual(R._lookup_link("TinEye", "https://tineye.com/search?url=https%3A%2F%2Fa.example%2Fb"),
                         "[TinEye](https://tineye.com/search?url=https%3A%2F%2Fa.example%2Fb)")

    def test_malformed_report_does_not_crash_the_renderer(self):
        rep = helpers.sample()
        rep["claims"][0]["manipulation"] = ["NOT_A_FLAG"]
        rep["claims"][0]["checks"] = {"quote": "oops"}
        rep["claims"][0]["evidence"] = [{"url": None}]
        self.assertIn("NOT_A_FLAG", R.render_markdown(rep, "en"))


if __name__ == "__main__":
    unittest.main()
