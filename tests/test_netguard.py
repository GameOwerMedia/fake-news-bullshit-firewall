"""The address guard: one rule for every network path (page fetch, redirects, robots.txt, verify, yt-dlp).

Nothing here touches the internet. Loopback servers stand in for "the network"; where a test needs the guard to let
loopback through, it says so explicitly. Each test is a regression for one SSRF finding of the 10.12.2026 audit.
"""
import socket
import socketserver
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import fixtures as X
import fnbf_fetch as F
import fnbf_media as M
import fnbf_netfetch as NF
import fnbf_netguard as G
import fnbf_schema as S
import fnbf_verify as V

REFUSED_IPS = [
    "0.0.0.0", "127.0.0.1", "10.1.2.3", "172.16.0.9", "192.168.1.1", "169.254.169.254", "224.0.0.1", "198.18.0.1", "240.0.0.1",
    "100.64.0.1", "100.100.100.200", "100.127.255.254",              # carrier-grade NAT / tailnet / a cloud metadata address
    "::1", "::", "fe80::1", "fc00::1", "fd12:3456::1", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:10.0.0.1", "::ffff:8.8.8.8",         # IPv4-mapped: the form itself is refused
    "64:ff9b::7f00:1", "64:ff9b::808:808", "64:ff9b:1::1",           # NAT64
    "::7f00:1", "2002:7f00:1::1", "2001:0:4136:e378:8000:63bf:3fff:fdd2",   # IPv4-compatible, 6to4, Teredo
]
ALLOWED_IPS = ["8.8.8.8", "93.184.216.34", "1.1.1.1", "2606:4700:4700::1111", "2001:4860:4860::8888"]


class Loopback(socketserver.ThreadingTCPServer):
    """A tiny HTTP server on 127.0.0.1 that records what it was asked. daemon threads, port 0."""
    daemon_threads = True
    allow_reuse_address = True


def serve(handler_factory):
    srv = Loopback(("127.0.0.1", 0), handler_factory)
    srv.hits = []
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    return srv


class Redirecting(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(4096).decode("latin-1").strip()
        self.server.hits.append(line)
        while self.rfile.readline(4096) not in (b"\r\n", b"\n", b""):
            pass
        target = self.server.location
        self.wfile.write(f"HTTP/1.1 302 Found\r\nLocation: {target}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())


class only_loopback:
    """Patch for the tests that need a loopback server: 127.0.0.1 passes and any port is allowed; every other rule stays."""

    def __init__(self, real=G.ip_problem):
        self._patches = [mock.patch.object(G, "ip_problem", lambda ip: None if str(ip) == "127.0.0.1" else real(ip)),
                         mock.patch.object(G, "ALLOWED_PORTS", None)]

    def __enter__(self):
        for p in self._patches:
            p.__enter__()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.__exit__(*exc)


class PortRuleTests(unittest.TestCase):
    def test_only_the_web_ports_are_contacted(self):
        for url in ("https://example.org:8443/x", "http://example.org:8080/", "https://example.org:22/", "http://93.184.216.34:6379/"):
            self.assertIn("port", G.url_problem(url) or "", url)
        for url in ("https://example.org/", "http://example.org:80/", "https://example.org:443/x"):
            self.assertIsNone(G.url_problem(url), url)

    def test_the_connection_itself_refuses_other_ports(self):
        with self.assertRaises(G.Refused):
            G.guarded_create_connection(("93.184.216.34", 8080))


class IpRuleTests(unittest.TestCase):
    def test_refused_ranges(self):
        for ip in REFUSED_IPS:
            self.assertTrue(G.ip_problem(ip), ip)

    def test_public_addresses_pass(self):
        for ip in ALLOWED_IPS:
            self.assertIsNone(G.ip_problem(ip), ip)

    def test_cgnat_literals_are_refused_by_the_string_check_of_the_fetcher(self):
        # Audit S2: url_problem used is_private/is_loopback/... and returned None for 100.64.0.0/10.
        for u in ("http://100.64.0.1/", "http://100.100.100.200/v.mp4", "https://100.127.255.254/x"):
            self.assertTrue(F.url_problem(u), u)

    def test_hidden_forms_of_internal_addresses_are_refused(self):
        for u in ("http://[::ffff:127.0.0.1]/", "http://[::ffff:7f00:1]/", "http://[64:ff9b::7f00:1]/", "http://127.1/", "http://2130706433/",
                  "http://0x7f.0.0.1/", "http://017700000001/", "http://0177.0.0.1/", "http://localhost/", "http://printer.local/", "http://intranet/"):
            self.assertTrue(F.url_problem(u), u)

    def test_ordinary_urls_pass_the_string_check(self):
        for u in ("https://news.example.com/a", "http://93.184.216.34/x", "https://[2606:4700:4700::1111]/"):
            self.assertIsNone(F.url_problem(u), u)

    def test_a_trailing_dot_does_not_hide_a_local_name_or_an_address(self):
        for u in ("http://localhost./", "http://127.0.0.1./x", "http://printer.local./", "http://10.0.0.5./", "https://metadata.internal./latest"):
            self.assertTrue(G.url_problem(u), u)
        self.assertIsNone(G.url_problem("https://news.example.com./a"))

    def test_a_host_name_that_cannot_be_encoded_or_holds_a_space_is_malformed_for_every_path(self):
        for host in ("exa..mple.com", "a" * 70 + ".example.com", "bad" + chr(0xFFFD) + ".example.com", ".example.com", "xn--.example.com"):
            why = G.url_problem("https://" + host + "/x")
            self.assertTrue(why and "cannot be encoded" in why, host)
            self.assertTrue(F.url_problem("https://" + host + "/x"), host)
        self.assertTrue(G.url_problem("https://a b.example.com/x"))
        self.assertIsNone(G.url_problem("https://" + chr(0x144) + "ews.example.com/a"))         # a name with a letter outside ASCII is fine
        self.assertIsNone(G.url_problem("https://xn--ews-owa.example.com/a"))


class ResolveTests(unittest.TestCase):
    def fake_dns(self, mapping):
        def gai(host, port, family=0, type=0, *a):
            addrs = mapping[host]
            return [(socket.AF_INET6 if ":" in a_ else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a_, port) if ":" not in a_ else (a_, port, 0, 0)) for a_ in addrs]
        return mock.patch.object(G, "_getaddrinfo", gai)

    def test_name_resolving_to_a_private_address_is_refused(self):
        with self.fake_dns({"rebind.example.com": ["10.0.0.7"], "cgnat.example.com": ["100.100.100.200"]}):
            for host in ("rebind.example.com", "cgnat.example.com"):
                self.assertIn("resolves to", V.safe_public(f"http://{host}/v.mp4") or "")

    def test_one_bad_address_among_good_ones_refuses_the_name(self):
        with self.fake_dns({"mixed.example.com": ["93.184.216.34", "127.0.0.1"]}):
            self.assertTrue(V.safe_public("https://mixed.example.com/"))

    def test_public_name_passes(self):
        with self.fake_dns({"ok.example.com": ["93.184.216.34", "2606:4700:4700::1111"]}):
            self.assertIsNone(V.safe_public("https://ok.example.com/"))

    def test_dns_failure_is_not_a_pass(self):
        def boom(*a, **k):
            raise socket.gaierror("no such host")
        with mock.patch.object(G, "_getaddrinfo", boom):
            self.assertIn("DNS failed", V.safe_public("https://nowhere.example.com/"))


class ConnectGuardTests(unittest.TestCase):
    """Audit S3: the name was checked, then resolved again by the HTTP library (DNS rebinding). Now the socket is
    connected to an address that was checked, and a name that resolves to a refused address is never contacted."""

    def test_default_get_never_connects_to_a_name_that_resolves_to_loopback(self):
        srv = serve(Redirecting)
        srv.location = "http://x/"
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]

        def rebind(host, p, *a, **k):   # a hostile name: looks public by name, resolves to the loopback server
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", p))]
        with mock.patch.object(G, "_getaddrinfo", rebind):
            with self.assertRaises(F.Refusal):
                F.default_get(f"http://rebind.example.com:{port}/secret")
        self.assertEqual(srv.hits, [], "the guard must refuse before any connection is made")

    def test_dns_is_asked_once_and_the_checked_address_is_the_one_used(self):
        srv = serve(Redirecting)
        srv.location = "http://x/"
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        calls = []

        def once(host, p, *a, **k):     # first answer: allowed; any second lookup would answer with something else
            calls.append(host)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1" if len(calls) == 1 else "10.9.9.9", p))]
        with only_loopback(), mock.patch.object(G, "_getaddrinfo", once):
            sock = G.guarded_create_connection(("anything.example.com", port), 5)
            self.assertEqual(sock.getpeername()[0], "127.0.0.1")
            sock.close()
        self.assertEqual(calls, ["anything.example.com"], "one resolution per connection: no second lookup to rebind")

    def test_redirect_to_an_internal_address_is_refused_before_it_is_requested(self):
        # Audit S3: the old verify fetch followed redirects with urlopen and judged the final URL afterwards.
        srv = serve(Redirecting)
        srv.location = "http://100.100.100.200/latest/meta-data/"
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        with only_loopback():
            with self.assertRaises(F.Refusal):
                F.default_get(f"http://127.0.0.1:{port}/start")
        self.assertEqual(len(srv.hits), 1, "only the first hop was requested")

    def test_redirect_to_a_name_that_resolves_to_a_private_address_is_refused(self):
        srv = serve(Redirecting)
        srv.location = "http://metadata.example.com/x"
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 80))]
        with only_loopback(), mock.patch.object(G, "_getaddrinfo", lambda *a, **k: private):
            with self.assertRaises(F.Refusal):
                F.default_get(f"http://127.0.0.1:{port}/start")

    def test_a_redirect_is_returned_as_it_is_when_the_fetcher_is_told_not_to_follow_it_and_robots_txt_never_follows(self):
        srv = serve(Redirecting)
        srv.location = "http://www.news.example.com/robots.txt"
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        with only_loopback():
            r = F.default_get(f"http://127.0.0.1:{port}/robots.txt", follow_redirects=False)
            allowed, note = F.robots_check(f"http://127.0.0.1:{port}/politics/a")
        self.assertEqual((r.status, r.headers.get("location")), (302, "http://www.news.example.com/robots.txt"))
        self.assertFalse(allowed)
        self.assertEqual(F.robots_status(note), F.ROBOTS_UNCHECKED, note)
        self.assertEqual(len(srv.hits), 2, "one request for each call: the redirect was never followed")

    def test_verify_fetch_goes_through_the_same_guard(self):
        srv = serve(Redirecting)
        srv.location = "http://100.100.100.200/"
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        with only_loopback():
            src = V.fetch(f"http://127.0.0.1:{port}/start", lambda u: None)
        self.assertIn("address guard", src.error)
        self.assertFalse(src.ok)
        self.assertEqual(len(srv.hits), 1)
        self.assertIn("address guard", V.fetch("http://100.100.100.200/x", lambda u: None).error)

    def test_the_opener_ignores_proxy_settings_from_the_environment(self):
        with mock.patch.dict("os.environ", {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"}):
            opener = G.build_opener()
        # urllib drops a ProxyHandler with no proxies from opener.handlers; the point is that none with settings remains
        self.assertEqual([h for h in opener.handlers if h.__class__.__name__ == "ProxyHandler"], [])


class RobotsRefusalTests(unittest.TestCase):
    """Audit S1: robots_check turned any FetchError, including a refusal by the guard, into 'allowed'."""
    URL = "https://news.example.com/a"
    ROBOTS = "https://news.example.com/robots.txt"

    def test_a_guard_refusal_at_the_robots_step_refuses_the_whole_fetch(self):
        net = X.FakeNet({self.ROBOTS: F.Refusal("news.example.com resolves to non-public address 10.0.0.5"), self.URL: X.resp(body=X.article_html(paragraphs=X.long_paragraphs()))})
        res = F.fetch_page(self.URL, http_get=net, archive=True)
        self.assertEqual(res.status, F.REFUSED)
        self.assertIn("address guard", res.error)
        self.assertEqual(net.calls, [self.ROBOTS], "neither the page nor an archive copy is requested")

    def test_robots_check_raises_on_a_refusal_and_disallows_on_a_failed_fetch(self):
        net = X.FakeNet({self.ROBOTS: F.Refusal("no")})
        with self.assertRaises(F.Refusal):
            F.robots_check(self.URL, net)
        allowed, note = F.robots_check(self.URL, X.FakeNet({self.ROBOTS: F.FetchError("timeout")}))
        self.assertFalse(allowed)
        self.assertIn("not reachable", note)
        allowed, note = F.robots_check(self.URL, X.FakeNet({self.ROBOTS: X.resp(status=503, body="oops", ctype="text/plain", url=self.ROBOTS)}))
        self.assertFalse(allowed)
        self.assertIn("HTTP 503", note)

    def test_a_page_refusal_is_refused_not_unreachable(self):
        net = X.FakeNet({self.URL: F.Refusal("10.0.0.5")})
        res = F.fetch_page(self.URL, http_get=net, archive=True)
        self.assertEqual(res.status, F.REFUSED)
        self.assertEqual(net.calls, [self.URL], "no archive lookup after a refusal")


def ytdlp_tools():
    return {n: {"name": n, "found": n == "yt-dlp", "path": n if n == "yt-dlp" else None} for n in M.MEDIA_TOOLS}


class Proc:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


class MediaPathTests(unittest.TestCase):
    """Audit S1: run_media checked the URL by string only, then started yt-dlp on it."""

    def run_media(self, url, **kw):
        calls = []

        def runner(argv, **k):
            calls.append(list(argv))
            return Proc(1, "", "should not run")
        with tempfile.TemporaryDirectory() as td:
            out = M.run_media(folder=Path(td), url=url, tools=ytdlp_tools(), runner=runner, **kw)
        return out, calls

    def test_internal_literals_never_reach_yt_dlp(self):
        for u in ("http://100.100.100.200/v.mp4", "http://100.64.0.1/v.mp4", "http://127.0.0.1/v.mp4", "http://[::ffff:127.0.0.1]/v.mp4"):
            out, calls = self.run_media(u)
            self.assertEqual(out["status"], "REFUSED", u)
            self.assertEqual(calls, [], u)
            self.assertEqual(S.validate(out["report"]), [])

    def test_a_name_that_resolves_to_a_private_address_never_reaches_yt_dlp(self):
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]
        with mock.patch.object(G, "_getaddrinfo", lambda *a, **k: private):   # what 127.0.0.1.nip.io does
            out, calls = self.run_media("http://127.0.0.1.nip.io/v.mp4")
        self.assertEqual(out["status"], "REFUSED")
        self.assertIn("resolves to", out["error"])
        self.assertEqual(calls, [])

    def test_a_guard_refusal_at_the_robots_step_stops_the_media_path(self):
        net = X.FakeNet({"https://video.example.com/robots.txt": F.Refusal("video.example.com resolves to non-public address 10.1.1.1")})
        out, calls = self.run_media("https://video.example.com/v.mp4", http_get=net, url_guard=lambda u: None)
        self.assertEqual(out["status"], "REFUSED")
        self.assertEqual(calls, [])

    def test_a_failed_robots_fetch_stops_the_media_path(self):
        for reply in (F.FetchError("timeout"), X.resp(status=503, body="oops", ctype="text/plain", url="https://video.example.com/robots.txt")):
            net = X.FakeNet({"https://video.example.com/robots.txt": reply})
            out, calls = self.run_media("https://video.example.com/v.mp4", http_get=net, url_guard=lambda u: None)
            self.assertEqual(out["status"], F.ROBOTS_UNCHECKED)          # could not be checked: not the site saying no
            self.assertEqual(calls, [])
            self.assertIn("could not be read", out["hint"])
            self.assertNotIn("disallows", out["hint"])
        net = X.FakeNet({"https://video.example.com/robots.txt": X.resp(body="User-agent: *\nDisallow: /\n", ctype="text/plain", url="https://video.example.com/robots.txt")})
        out, calls = self.run_media("https://video.example.com/v.mp4", http_get=net, url_guard=lambda u: None)
        self.assertEqual(out["status"], F.ROBOTS)
        self.assertIn("disallows", out["hint"])

    def test_yt_dlp_runs_behind_the_guard_proxy_and_the_url_follows_a_double_dash(self):
        out, calls = self.run_media("https://video.example.com/v.mp4", ignore_robots=True, url_guard=lambda u: None)
        argv = calls[0]
        self.assertIn("--proxy", argv)
        self.assertTrue(argv[argv.index("--proxy") + 1].startswith("http://127.0.0.1:"))
        self.assertEqual(argv[-2:], ["--", "https://video.example.com/v.mp4"])

    def test_a_refusal_by_the_proxy_is_reported_as_a_refusal(self):

        def runner(argv, **k):   # yt-dlp tries an internal address through the proxy that was given to it
            proxy = argv[argv.index("--proxy") + 1]
            host, port = proxy[len("http://"):].split(":")
            with socket.create_connection((host, int(port)), 5) as s:
                s.sendall(b"CONNECT 100.100.100.200:443 HTTP/1.1\r\nHost: 100.100.100.200:443\r\n\r\n")
                self.assertIn(b" 403 ", s.recv(4096))
            return Proc(1, "", "ERROR: Tunnel connection failed: 403 Forbidden")
        with tempfile.TemporaryDirectory() as td:
            out = M.run_media(folder=Path(td), url="https://video.example.com/v.mp4", tools=ytdlp_tools(), runner=runner,
                              ignore_robots=True, url_guard=lambda u: None)
        self.assertEqual(out["status"], "REFUSED")
        self.assertIn("100.100.100.200", out["error"])


class GuardProxyTests(unittest.TestCase):
    def ask(self, proxy, raw):
        host, port = proxy.url[len("http://"):].split(":")
        with socket.create_connection((host, int(port)), 5) as s:
            s.sendall(raw)
            return s.recv(4096)

    def test_internal_destinations_get_403_and_are_recorded(self):
        with G.GuardProxy() as p:
            for target in ("100.100.100.200:80", "127.0.0.1:80", "10.0.0.1:443", "[::ffff:127.0.0.1]:80"):
                reply = self.ask(p, f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode())
                self.assertIn(b" 403 ", reply, target)
            reply = self.ask(p, b"GET http://169.254.169.254/latest/meta-data/ HTTP/1.1\r\nHost: 169.254.169.254\r\n\r\n")
            self.assertIn(b" 403 ", reply)
            self.assertEqual(len(p.refused), 5)

    def test_a_checked_destination_is_tunnelled(self):
        class Echo(socketserver.StreamRequestHandler):
            def handle(self):
                self.wfile.write(b"echo:" + self.rfile.readline())
        srv = serve(Echo)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        with mock.patch.object(G, "ALLOWED_PORTS", None), G.GuardProxy(check=lambda ip: None if str(ip) == "127.0.0.1" else G.ip_problem(ip)) as p:
            host, pport = p.url[len("http://"):].split(":")
            with socket.create_connection((host, int(pport)), 5) as s:
                s.sendall(f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
                self.assertIn(b" 200 ", s.recv(4096))
                s.sendall(b"hello\n")
                s.settimeout(5)
                got = b""
                while not got.endswith(b"\n"):
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    got += chunk
            self.assertEqual(got, b"echo:hello\n")
            self.assertEqual(p.refused, [])


class NetfetchSafetyTests(unittest.TestCase):
    def test_https_to_http_redirect_downgrade_is_refused(self):
        opened = []

        class FakeResp:
            status = 302
            def getheaders(self):
                return [("Location", "http://news.example.com/a")]
            def read(self, n):
                return b""

        class FakeConn:
            def request(self, *a, **k):
                pass
            def getresponse(self):
                return FakeResp()
            def close(self):
                pass

        def opener(scheme, host, ip, port, timeout):
            opened.append((scheme, host, port))
            return FakeConn()

        fetch = NF.make_fetcher(resolver=lambda h, p: ["93.184.216.34"], opener=opener)
        with self.assertRaises(NF.Refused):
            fetch("https://news.example.com/a")
        self.assertEqual(opened, [("https", "news.example.com", 443)])

    def test_unencodable_idna_host_raises_refused_not_unicode_error(self):
        fetch = NF.make_fetcher(resolver=lambda h, p: ["93.184.216.34"])
        with self.assertRaises(NF.Refused):
            fetch("http://\uffff.example.com/")


if __name__ == "__main__":
    unittest.main()
