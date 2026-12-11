"""robots.txt handling: offline, fake network."""
import unittest

import fixtures as X
import fnbf_fetch as F

URL = "https://news.example.com/politics/a"
ROBOTS = "https://news.example.com/robots.txt"
PAGE = X.resp(body=X.article_html(paragraphs=X.long_paragraphs()), url=URL)


def robots(text, status=200):
    return X.resp(status=status, body=text, ctype="text/plain", url=ROBOTS)


class RobotsTests(unittest.TestCase):
    def test_disallowed_for_everyone_is_not_fetched(self):
        net = X.FakeNet({ROBOTS: robots("User-agent: *\nDisallow: /politics/\n"), URL: PAGE})
        res = F.fetch_page(URL, http_get=net, archive=True)
        self.assertEqual(res.status, F.ROBOTS)
        self.assertEqual(net.calls, [ROBOTS], "neither the page nor an archive is asked")

    def test_disallowed_for_fnbf_only(self):
        net = X.FakeNet({ROBOTS: robots("User-agent: FNBF\nDisallow: /\n\nUser-agent: *\nAllow: /\n"), URL: PAGE})
        self.assertEqual(F.fetch_page(URL, http_get=net).status, F.ROBOTS)

    def test_other_agent_rules_do_not_apply(self):
        net = X.FakeNet({ROBOTS: robots("User-agent: GPTBot\nDisallow: /\n"), URL: PAGE})
        self.assertEqual(F.fetch_page(URL, http_get=net).status, F.OK)

    def test_allowed_path(self):
        net = X.FakeNet({ROBOTS: robots("User-agent: *\nDisallow: /private/\n"), URL: PAGE})
        res = F.fetch_page(URL, http_get=net)
        self.assertEqual(res.status, F.OK)
        self.assertEqual(net.calls, [ROBOTS, URL])

    def test_missing_robots_means_no_rules(self):
        for code in (401, 403, 404, 410, 429):
            net = X.FakeNet({ROBOTS: robots("", status=code), URL: PAGE})
            self.assertEqual(F.fetch_page(URL, http_get=net).status, F.OK, code)

    def test_server_error_or_no_answer_is_disallowed(self):
        for code in (500, 503):
            net = X.FakeNet({ROBOTS: robots("oops", status=code), URL: PAGE})
            res = F.fetch_page(URL, http_get=net, archive=True)
            self.assertEqual(res.status, F.ROBOTS_UNCHECKED, code)
            self.assertEqual(net.calls, [ROBOTS], "neither the page nor an archive is asked")
            self.assertTrue(any(f"robots.txt answered HTTP {code}" in n for n in res.notes))
        net = X.FakeNet({ROBOTS: F.FetchError("timeout"), URL: PAGE})
        res = F.fetch_page(URL, http_get=net, archive=True)
        self.assertEqual(res.status, F.ROBOTS_UNCHECKED)
        self.assertEqual(net.calls, [ROBOTS], "neither the page nor an archive is asked")
        self.assertTrue(any("robots.txt not reachable" in n for n in res.notes))

    def test_a_robots_txt_cut_at_the_read_limit_is_not_read_as_rules(self):
        cut = robots("User-agent: *\nAllow: /\n")
        cut.truncated = True
        net = X.FakeNet({ROBOTS: cut, URL: PAGE})
        res = F.fetch_page(URL, http_get=net, archive=True)
        self.assertEqual(res.status, F.ROBOTS_UNCHECKED)
        self.assertEqual(net.calls, [ROBOTS], "neither the page nor an archive is asked")
        self.assertTrue(any("rules are not guessed" in n for n in res.notes))

    def test_ignore_robots_is_opt_in_and_noted(self):
        net = X.FakeNet({ROBOTS: robots("User-agent: *\nDisallow: /\n"), URL: PAGE})
        res = F.fetch_page(URL, http_get=net, ignore_robots=True)
        self.assertEqual(res.status, F.OK)
        self.assertEqual(net.calls, [URL])
        self.assertTrue(any("--ignore-robots" in n for n in res.notes))

    def test_check_report_for_robots(self):
        import tempfile
        from pathlib import Path
        import fnbf_check
        import fnbf_schema
        with tempfile.TemporaryDirectory() as d:
            net = X.FakeNet({ROBOTS: robots("User-agent: *\nDisallow: /\n"), URL: PAGE})
            out = fnbf_check.run_check(url=URL, home=Path(d), http_get=net)
            self.assertEqual((out["status"], out["exit"], out["claims"]), (F.ROBOTS, 4, 0))
            self.assertIn("--ignore-robots", out["hint"])
            self.assertEqual(fnbf_schema.validate(out["report"]), [])
            out = fnbf_check.run_check(url=URL, home=Path(d), http_get=net, ignore_robots=True)
            self.assertEqual(out["status"], F.OK)

    def test_check_report_when_robots_cannot_be_read_does_not_say_the_site_disallows(self):
        import tempfile
        from pathlib import Path
        import fnbf_check
        import fnbf_render
        import fnbf_schema
        with tempfile.TemporaryDirectory() as d:
            net = X.FakeNet({ROBOTS: robots("oops", status=503), URL: PAGE})
            out = fnbf_check.run_check(url=URL, home=Path(d), http_get=net)
            self.assertEqual((out["status"], out["exit"], out["claims"]), (F.ROBOTS_UNCHECKED, 5, 0))
            self.assertEqual(net.calls, [ROBOTS], "the page itself was not requested")
            self.assertIn("could not be read", out["hint"])
            self.assertNotIn("disallows", out["hint"])
            self.assertEqual(fnbf_schema.validate(out["report"]), [])
            text = fnbf_render.render(out["report"]) if hasattr(fnbf_render, "render") else str(out["report"])
            self.assertIn("ROBOTS_UNCHECKED", text)
            self.assertIn("could not be checked", text)
            self.assertNotIn("disallows", text)


if __name__ == "__main__":
    unittest.main()
