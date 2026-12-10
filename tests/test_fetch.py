import gzip
import unittest
import urllib.error
import urllib.request

import fixtures as X
import fnbf_fetch as F

URL = "https://news.example.com/a"
LONG = X.article_html(paragraphs=X.long_paragraphs())
TEASER = X.article_html(paragraphs=X.BODY[:2], extra_body="<div class='paywall'><p>Subscribe to continue reading this article.</p></div>")


class FetchTests(unittest.TestCase):
    def fetch(self, r, **kw):
        net = X.FakeNet(default=r)
        return F.fetch_page(URL, http_get=net, **kw), net

    def test_ok(self):
        res, net = self.fetch(X.resp(body=LONG))
        self.assertEqual(res.status, F.OK)
        self.assertEqual(res.page["title"], "Council votes on bridge budget")
        self.assertEqual(net.calls, [URL])
        self.assertIsNone(res.block)

    def test_access_denied_is_blocked_and_archive_is_never_used(self):
        for code in (401, 402, 403, 429, 451):
            res, net = self.fetch(X.resp(status=code, body="<html><body>denied</body></html>"), archive=True)
            self.assertEqual(res.status, F.BLOCKED, code)
            self.assertEqual(net.calls, [URL], f"{code}: no archive lookup for a blocked page")

    def test_captcha_page_is_blocked(self):
        html = "<html><head><title>Check</title></head><body><div class='g-recaptcha' data-sitekey='x'></div><p>Please verify.</p></body></html>"
        res, _ = self.fetch(X.resp(body=html))
        self.assertEqual((res.status, res.block["kind"]), (F.BLOCKED, "CAPTCHA"))

    def test_bot_check_page_is_blocked(self):
        res, _ = self.fetch(X.resp(body="<html><head><title>Just a moment...</title></head><body>Checking your browser before accessing the site.</body></html>"))
        self.assertEqual((res.status, res.block["kind"]), (F.BLOCKED, "BOT_CHECK"))

    def test_recaptcha_on_a_real_article_is_not_a_block(self):
        res, _ = self.fetch(X.resp(body=X.article_html(paragraphs=X.long_paragraphs(), extra_body="<div class='g-recaptcha'></div>")))
        self.assertEqual(res.status, F.OK)

    def test_login_redirect_is_blocked(self):
        res, _ = self.fetch(X.resp(url="https://news.example.com/login?next=/a",
                                   body="<html><body><form><input type='password'></form><p>Sign in to continue.</p></body></html>"))
        self.assertEqual((res.status, res.block["kind"]), (F.BLOCKED, "LOGIN"))

    def test_paywall_teaser_is_blocked(self):
        res, _ = self.fetch(X.resp(body=TEASER))
        self.assertEqual((res.status, res.block["kind"]), (F.BLOCKED, "PAYWALL"))

    def test_long_article_with_paywall_marker_is_read_with_a_note(self):
        html = X.article_html(paragraphs=X.long_paragraphs(), extra_body="<p>Subscribe to continue reading more stories.</p>")
        res, _ = self.fetch(X.resp(body=html))
        self.assertEqual(res.status, F.OK)
        self.assertTrue(any("paywall" in n for n in res.notes))

    def test_gone_page_is_unreachable_without_archive_by_default(self):
        res, net = self.fetch(X.resp(status=404, body="<html><body><p>Not found.</p></body></html>"))
        self.assertEqual((res.status, res.error), (F.UNREACHABLE, "HTTP 404"))
        self.assertEqual(net.calls, [URL])

    def test_network_error_is_unreachable(self):
        res, _ = self.fetch(F.FetchError("timeout"))
        self.assertEqual(res.status, F.UNREACHABLE)

    def test_archive_fallback_for_a_gone_page(self):
        api = "https://archive.org/wayback/available?url=" + "https%3A%2F%2Fnews.example.com%2Fa"
        snap = "https://web.archive.org/web/20260301120000id_/https://news.example.com/a"
        net = X.FakeNet({
            URL: X.resp(status=404, body="<html><body>gone</body></html>"),
            api: X.resp(ctype="application/json", body='{"archived_snapshots": {"closest": {"available": true, "status": "200", '
                        '"timestamp": "20260301120000", "url": "http://web.archive.org/web/20260301120000/https://news.example.com/a"}}}'),
            snap: X.resp(body=LONG, url=snap)})
        res = F.fetch_page(URL, http_get=net, archive=True)
        self.assertEqual((res.status, res.source), (F.OK, "archive"))
        self.assertEqual(res.archive["timestamp"], "20260301120000")
        self.assertTrue(any("web-archive capture of 20260301120000" in n for n in res.notes))
        self.assertEqual(res.url, URL)

    def test_archive_without_capture_stays_unreachable(self):
        net = X.FakeNet({URL: X.resp(status=410, body="gone")}, default=X.resp(ctype="application/json", body='{"archived_snapshots": {}}'))
        res = F.fetch_page(URL, http_get=net, archive=True)
        self.assertEqual(res.status, F.UNREACHABLE)
        self.assertTrue(any("no archive capture" in n for n in res.notes))

    def test_non_text_content(self):
        res, _ = self.fetch(X.resp(ctype="application/pdf", body=b"%PDF-1.7"))
        self.assertEqual(res.status, F.NOT_TEXT)

    def test_script_rendered_page_has_no_text(self):
        res, _ = self.fetch(X.resp(body="<html><body><div id='app'></div><script src='/app.js'></script></body></html>"))
        self.assertEqual(res.status, F.NO_TEXT)

    def test_refused_addresses_never_reach_the_network(self):
        net = X.FakeNet(default=X.resp(body=LONG))
        for bad in ("file:///etc/passwd", "ftp://example.com/x", "http://localhost/x", "http://127.0.0.1/x", "http://" + ".".join(("10", "1", "2", "3")) + "/x",
                    "http://[::1]/x", "https://user:pw@example/x", "http://intranet/x", "", "javascript:alert(1)"):
            self.assertEqual(F.fetch_page(bad, http_get=net).status, F.REFUSED, bad)
        self.assertEqual(net.calls, [])

    def test_redirect_to_a_private_address_is_refused(self):
        h = F._SafeRedirect()
        req = urllib.request.Request("https://news.example.com/a")
        with self.assertRaises(urllib.error.URLError):
            h.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1:8080/admin")
        with self.assertRaises(urllib.error.URLError):
            h.redirect_request(req, None, 302, "Found", {}, "file:///etc/passwd")
        with self.assertRaises(urllib.error.URLError) as cm:
            h.redirect_request(req, None, 302, "Found", {}, "http://news.example.com/a")
        self.assertIsNotNone(F.fnbf_netguard.refusal_of(cm.exception))
        self.assertIsNotNone(h.redirect_request(urllib.request.Request("http://news.example.com/a"), None, 301, "Moved", {}, "https://news.example.com/a"))
        self.assertEqual(h.max_redirections, F.MAX_REDIRECTS)

    def test_gzip_is_decoded_and_bounded(self):
        body, trunc = F._gunzip(gzip.compress(b"a" * 5000), "gzip", 1000)
        self.assertEqual((len(body), trunc), (1000, True))
        self.assertEqual(F._gunzip(b"plain", "identity", 10), (b"plain", False))
        with self.assertRaises(F.FetchError):
            F._gunzip(b"not-valid-gzip", "gzip", 1000)

    def test_snapshot_urls(self):
        self.assertEqual(F.snapshot_raw_url("http://web.archive.org/web/20260301120000/https://news.example.com/a"),
                         "https://web.archive.org/web/20260301120000id_/https://news.example.com/a")
        self.assertIsNone(F.snapshot_raw_url("https://evil.example.com/web/20260301120000/https://news.example.com/a"))

    def test_user_agent_is_honest(self):
        self.assertIn("FNBF", F.UA)
        self.assertNotIn("Chrome", F.UA)
        self.assertIn("https://github.com/GameOwerMedia/fake-news-bullshit-firewall", F.UA)


if __name__ == "__main__":
    unittest.main()
