"""robots.txt handling: offline, fake network."""
import unittest
from urllib.parse import urljoin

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


class Redirector:
    """A fetcher that can be told not to follow redirects (as the reference fetcher can); with follow_redirects=True it follows."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, timeout=25, max_bytes=3_000_000, follow_redirects=True):
        self.calls.append((url, follow_redirects))
        r = self.routes[url]
        loc = r.headers.get("location")
        if follow_redirects and loc and 300 <= r.status < 400:
            return self(urljoin(url, loc), timeout, max_bytes, follow_redirects)
        return r


WWW_ROBOTS = "https://www.news.example.com/robots.txt"
ALLOW_ALL = "User-agent: *\nAllow: /\n"


def moved(status, to):
    return X.resp(status=status, body="", headers={"location": to}, url=ROBOTS)


class RobotsRedirectTests(unittest.TestCase):
    """robots.txt is never read through a redirect: any 3xx answer, also to a www. variant or to the same host with another
    scheme, means it could not be checked, and the page is not fetched."""

    def check(self, net, url=URL):
        res = F.fetch_page(url, http_get=net, archive=True)
        self.assertEqual(res.status, F.ROBOTS_UNCHECKED, res.error)
        self.assertTrue(any(F.UNCHECKED_MARK in n for n in res.notes), res.notes)
        return res

    def test_a_fetcher_that_can_be_told_gets_the_robots_request_without_following(self):
        for status in (301, 302, 303, 307, 308):
            for target in (WWW_ROBOTS, ROBOTS + "?again", "https://news.example.com/other/robots.txt"):
                with self.subTest(status=status, target=target):
                    net = Redirector({ROBOTS: moved(status, target), WWW_ROBOTS: robots(ALLOW_ALL),
                                      target: robots("", status=404), URL: PAGE})
                    self.check(net)
                    self.assertEqual(net.calls, [(ROBOTS, False)], "one request, not followed, and no page request")

    def test_a_redirect_to_a_missing_robots_txt_is_not_read_as_no_rules(self):
        net = Redirector({ROBOTS: moved(301, WWW_ROBOTS), WWW_ROBOTS: robots("", status=404), URL: PAGE})
        self.check(net)
        net = Redirector({ROBOTS: moved(302, WWW_ROBOTS), WWW_ROBOTS: robots(ALLOW_ALL), URL: PAGE})
        self.check(net)

    def test_the_same_host_with_another_scheme_is_another_address(self):
        http_url = "http://news.example.com/politics/a"
        net = Redirector({"http://news.example.com/robots.txt": moved(301, ROBOTS), ROBOTS: robots(ALLOW_ALL), http_url: PAGE})
        self.check(net, http_url)
        self.assertEqual(net.calls, [("http://news.example.com/robots.txt", False)])

    def test_a_fetcher_that_follows_redirects_itself_is_judged_by_the_address_that_answered(self):
        for answer in (X.resp(status=404, body="", ctype="text/plain", url=WWW_ROBOTS),
                       X.resp(status=200, body=ALLOW_ALL, ctype="text/plain", url=WWW_ROBOTS),
                       X.resp(status=200, body=ALLOW_ALL, ctype="text/plain", url="http://news.example.com/robots.txt"),
                       X.resp(status=404, body="", ctype="text/plain", url="https://news.example.com/robots.txt?x=1")):
            with self.subTest(url=answer.url, status=answer.status):
                net = X.FakeNet({ROBOTS: answer, URL: PAGE})
                self.check(net)
                self.assertEqual(net.calls, [ROBOTS])
        net = X.FakeNet({ROBOTS: X.resp(status=404, body="", ctype="text/plain", url="HTTPS://NEWS.EXAMPLE.COM/robots.txt"), URL: PAGE})
        self.assertEqual(F.fetch_page(URL, http_get=net).status, F.OK)             # the same address in other letters is the same address

    def test_a_missing_robots_txt_answered_from_another_address_is_no_answer_however_the_address_differs(self):
        for answered in ("https://news.example.com/other/robots.txt", "https://news.example.com:8443/robots.txt",
                         "https://news.example.com/robots.txt?x=1", "https://other.example.com/robots.txt"):
            for status in (404, 403, 410):
                with self.subTest(answered=answered, status=status):
                    net = X.FakeNet({ROBOTS: X.resp(status=status, body="", ctype="text/plain", url=answered), URL: PAGE})
                    self.check(net)
                    self.assertEqual(net.calls, [ROBOTS])

    def test_a_missing_robots_txt_at_its_own_address_still_means_no_rules(self):
        net = Redirector({ROBOTS: robots("", status=404), URL: PAGE})
        self.assertEqual(F.fetch_page(URL, http_get=net).status, F.OK)
        self.assertEqual(net.calls[0], (ROBOTS, False))


if __name__ == "__main__":
    unittest.main()
