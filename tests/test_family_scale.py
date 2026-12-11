"""The whole Bullshit Firewall family uses one scale, 0 to 999. No text in this repository may name another scale."""
import re
import unittest

from helpers import ROOT
from test_repo import text_files


class ScaleTextTests(unittest.TestCase):
    OLD = re.compile(r"\b0\s*(?:-|to|\u2013)\s*9999\b", re.I)

    def test_no_text_names_the_old_scale(self):
        for p in text_files():
            if p.name == "test_family_scale.py":
                continue
            self.assertIsNone(self.OLD.search(p.read_text(encoding="utf-8", errors="replace")), f"{p.relative_to(ROOT)} names the old scale")

    def test_the_render_module_and_the_docs_say_0_to_999(self):
        import fnbf_render
        self.assertEqual(fnbf_render.MAX_LEVEL, 999)
        self.assertIn("0-999", (ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts" / "fnbf_render.py").read_text(encoding="utf-8"))
        self.assertIn("0 to 999", (ROOT / "docs" / "verdict-scale.md").read_text(encoding="utf-8"))
        self.assertIn("0-999", (ROOT / "NOTICE").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
