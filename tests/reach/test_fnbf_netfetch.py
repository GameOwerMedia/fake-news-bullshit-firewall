"""Offline tests for the reference fetcher fnbf_netfetch: address guard, redirects, size caps, headers. No socket is opened:
a fake resolver and a fake connection stand in for DNS and TCP."""
from __future__ import annotations

import gzip
import socket

import pytest

import fnbf_netfetch as nf


@pytest.mark.parametrize("addr", [
    "127.0.0.1", "127.255.255.254", "10.0.0.5", "172.16.0.1", "172.31.255.255", "192.168.1.1", "169.254.169.254", "100.64.0.1", "100.127.255.255", "0.0.0.0",
    "224.0.0.1", "255.255.255.255", "240.0.0.1", "192.0.0.1", "198.18.0.1", "::1", "::", "fe80::1", "fc00::1", "fd12:3456::1", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:10.0.0.1", "::ffff:169.254.169.254", "64:ff9b::7f00:1", "64:ff9b::a00:1", "2002:7f00:1::", "2002:a9fe:a9fe::", "not-an-ip", "",
])
def test_non_public_addresses_are_refused(addr):
    assert nf.address_problem(addr), addr


def test_shared_address_space_has_its_own_reason():
    assert "100.64.0.0/10" in nf.address_problem("100.64.0.1") and "100.64.0.0/10" in nf.address_problem("100.127.255.254")
    assert nf.address_problem("100.128.0.1") is None and nf.address_problem("100.63.255.255") is None


@pytest.mark.parametrize("addr", ["8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:4700:4700::1111", "2001:4860:4860::8888"])
def test_public_addresses_are_allowed(addr):
    assert nf.address_problem(addr) is None, addr


@pytest.mark.parametrize("addr", ["::ffff:8.8.8.8", "64:ff9b::808:808", "2002:808:808::1", "::8.8.8.8"])
def test_translation_forms_are_refused_even_with_a_public_address_inside(addr):
    # FNBF is stricter than the reference fetcher it started from: these forms are refused outright, never judged by the IPv4 inside
    assert nf.address_problem(addr) is not None, addr


@pytest.mark.parametrize("url,bad", [
    ("https://example.com/x", False), ("http://example.com:80/", False), ("https://example.com:443/", False),
    ("ftp://example.com/", True), ("file:///etc/passwd", True), ("gopher://x/", True), ("https://u:p@example.com/", True), ("https://u@example.com/", True),
    ("https://example.com:6379/", True), ("https://example.com:22/", True), ("https:///x", True), ("", True), (None, True), ("https://exa mple.com/", True),
    ("https://example.com/\n", True), ("https://example.com/" + "a" * 3000, True), ("https://[::1]:99999/", True),
])
def test_url_problem(url, bad):
    assert bool(nf.url_problem(url)) is bad, url


class FakeResponse:
    def __init__(self, status, headers, body):
        self.status, self._h, self._b, self._pos = status, headers, body, 0

    def getheaders(self):
        return list(self._h)

    def read(self, n=-1):
        end = len(self._b) if n is None or n < 0 else min(len(self._b), self._pos + n)
        chunk, self._pos = self._b[self._pos:end], end
        return chunk


class FakeConn:
    def __init__(self, script, log, ip, host):
        self.script, self.log, self.ip, self.host = script, log, ip, host
        self.closed = False

    def request(self, method, path, headers=None):
        self.log.append({"method": method, "path": path, "headers": dict(headers or {}), "ip": self.ip, "host": self.host})

    def getresponse(self):
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self):
        self.closed = True


def fetcher(script, hosts=None, **kw):
    log = []
    table = hosts or {}

    def resolver(host, port):
        return table.get(host, ["93.184.216.34"])

    def opener(scheme, host, ip, port, timeout):
        return FakeConn(script, log, ip, host)
    return nf.make_fetcher(resolver=resolver, opener=opener, **kw), log


def test_plain_get_returns_the_final_response():
    f, log = fetcher([FakeResponse(200, [("Content-Type", "text/html"), ("X-A", "1"), ("x-a", "2")], b"hello")])
    r = f("https://example.com/a?b=1", "GET", {"User-Agent": "t/1"})
    assert r.status == 200 and r.body == b"hello" and r.url == "https://example.com/a?b=1" and r.headers["content-type"] == "text/html" and r.headers["x-a"] == "1, 2"
    assert log[0]["path"] == "/a?b=1" and log[0]["ip"] == "93.184.216.34" and log[0]["headers"]["User-Agent"] == "t/1" and r.truncated is False


def test_non_ascii_path_and_query_are_percent_encoded_before_the_request():
    # http.client encodes the request line as ASCII: a raw non-ASCII path used to end in UnicodeEncodeError
    f, log = fetcher([FakeResponse(200, [], b"x")])
    f("https://example.com/Zażółć/gęślą?q=żółw&a=b%20c", "GET", {})
    assert log[0]["path"] == "/Za%C5%BC%C3%B3%C5%82%C4%87/g%C4%99%C5%9Bl%C4%85?q=%C5%BC%C3%B3%C5%82w&a=b%20c"
    assert log[0]["path"].isascii()


def test_only_get_and_head():
    f, log = fetcher([])
    for m in ("POST", "PUT", "DELETE", "CONNECT"):
        with pytest.raises(nf.Refused):
            f("https://example.com/", m, {})
    assert log == []


def test_a_call_without_headers_still_names_the_tool():
    # the research engine calls http_get(url) with no headers; a request with no User-Agent is refused by many servers
    f, log = fetcher([FakeResponse(200, [], b"x")])
    f("https://example.com/")
    assert log[0]["headers"]["User-Agent"].startswith("Mozilla/5.0 (compatible; FNBF/")
    f2, log2 = fetcher([FakeResponse(200, [], b"x")])
    f2("https://example.com/", "GET", {"User-Agent": "mine/1"})
    assert log2[0]["headers"]["User-Agent"] == "mine/1"


def test_credentials_and_host_headers_from_the_caller_are_dropped():
    f, log = fetcher([FakeResponse(200, [], b"x")])
    f("https://example.com/", "GET", {"Cookie": "a=b", "Authorization": "Bearer x", "Proxy-Authorization": "y", "Host": "evil", "Content-Length": "9", "User-Agent": "t"})
    assert set(log[0]["headers"]) == {"User-Agent", "Accept-Encoding", "Connection"}


def test_private_resolution_is_refused_before_any_connection():
    for ip in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "100.64.1.1", "::1", "::ffff:192.168.0.1"):
        f, log = fetcher([FakeResponse(200, [], b"x")], hosts={"example.com": [ip]})
        with pytest.raises(nf.Refused):
            f("https://example.com/", "GET", {})
        assert log == []


def test_one_private_address_among_public_ones_refuses_the_host():
    f, log = fetcher([FakeResponse(200, [], b"x")], hosts={"example.com": ["93.184.216.34", "10.0.0.1"]})
    with pytest.raises(nf.Refused):
        f("https://example.com/", "GET", {})


def test_redirect_to_a_private_address_is_refused_at_the_hop():
    f, log = fetcher([FakeResponse(302, [("Location", "http://internal.example.net/admin")], b"")], hosts={"internal.example.net": ["192.168.0.10"]})
    with pytest.raises(nf.Refused):
        f("https://example.com/", "GET", {})
    assert len(log) == 1


@pytest.mark.parametrize("location", ["http://127.0.0.1/", "http://[::1]/", "http://2130706433/", "http://0x7f.1/", "http://017700000001/", "http://localhost:80/",
                                      "file:///etc/passwd", "ftp://example.com/x", "http://u:p@example.com/", "http://example.com:6379/"])
def test_redirect_targets_are_checked(location):
    hosts = {"127.0.0.1": ["127.0.0.1"], "2130706433": ["127.0.0.1"], "0x7f.1": ["127.0.0.1"], "017700000001": ["127.0.0.1"], "localhost": ["127.0.0.1"]}
    f, log = fetcher([FakeResponse(301, [("Location", location)], b""), FakeResponse(200, [], b"leak")], hosts=hosts)
    with pytest.raises(nf.Refused):
        f("https://example.com/", "GET", {})
    assert len(log) == 1


def test_https_to_http_redirect_downgrade_is_refused():
    f, log = fetcher([FakeResponse(302, [("Location", "http://example.com/x")], b""), FakeResponse(200, [], b"forged")])
    with pytest.raises(nf.Refused):
        f("https://example.com/x", "GET", {})
    assert len(log) == 1


def test_redirect_chain_is_followed_and_reported():
    f, log = fetcher([FakeResponse(301, [("Location", "/b")], b""), FakeResponse(302, [("Location", "https://other.example.org/c")], b""), FakeResponse(200, [], b"end")])
    r = f("https://example.com/a", "GET", {})
    assert r.url == "https://other.example.org/c" and r.body == b"end" and r.redirects == ["https://example.com/a", "https://example.com/b"]
    assert [e["host"] for e in log] == ["example.com", "example.com", "other.example.org"]


def test_redirect_loop_and_cap():
    f, _ = fetcher([FakeResponse(302, [("Location", "/again")], b"")] * 20)
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/", "GET", {})
    assert e.value.code == "TOO_MANY_REDIRECTS"


def test_body_cap_truncates_and_flags():
    f, _ = fetcher([FakeResponse(200, [], b"x" * 5000)], max_bytes=1000)
    r = f("https://example.com/", "GET", {})
    assert len(r.body) == 1000 and r.truncated is True


def test_compressed_bomb_is_capped():
    bomb = gzip.compress(b"\x00" * 50_000_000)
    f, _ = fetcher([FakeResponse(200, [("Content-Encoding", "gzip")], bomb)], max_bytes=100_000)
    r = f("https://example.com/", "GET", {})
    assert len(r.body) == 100_000 and r.truncated is True


def test_bad_compressed_data_and_unknown_encoding():
    f, _ = fetcher([FakeResponse(200, [("Content-Encoding", "gzip")], b"not gzip")])
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/", "GET", {})
    assert e.value.code == "BAD_RESPONSE"
    f, _ = fetcher([FakeResponse(200, [("Content-Encoding", "br")], b"x")])
    with pytest.raises(nf.FetchError):
        f("https://example.com/", "GET", {})


def test_head_has_no_body():
    f, log = fetcher([FakeResponse(200, [("X-Y", "z")], b"ignored")])
    r = f("https://example.com/", "HEAD", {})
    assert r.body == b"" and log[0]["method"] == "HEAD"


def test_transport_errors_become_fetch_errors_with_codes():
    for exc, code in ((socket.timeout("t"), "TIMEOUT"), (ConnectionResetError("r"), "CONNECT")):
        f, _ = fetcher([exc])
        with pytest.raises(nf.FetchError) as e:
            f("https://example.com/", "GET", {})
        assert e.value.code == code and not isinstance(e.value, nf.Refused)


def test_dns_failure_is_a_fetch_error():
    def bad_resolver(host, port):
        raise nf.FetchError("no such host", "DNS")
    f = nf.make_fetcher(resolver=bad_resolver)
    with pytest.raises(nf.FetchError) as e:
        f("https://nonexistent.example/", "GET", {})
    assert e.value.code == "DNS"


def test_refused_is_a_fetch_error_with_its_own_code():
    assert issubclass(nf.Refused, nf.FetchError) and nf.Refused("x").code == "REFUSED_BY_GUARD"


def test_proxy_environment_is_ignored(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    f, log = fetcher([FakeResponse(200, [], b"x")])
    f("https://example.com/", "GET", {})
    assert log[0]["ip"] == "93.184.216.34"


# ------------------------------------------------------------------------------------------------ one deadline for the whole call

class _Tick:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class _Sock:
    def __init__(self):
        self.timeouts = []

    def settimeout(self, v):
        self.timeouts.append(v)


class _SlowResponse:
    """A body that arrives one byte at a time, each byte after ``gap`` seconds of the fake clock."""
    status = 200

    def __init__(self, clk, gap):
        self.clk, self.gap, self.reads = clk, gap, 0

    def getheaders(self):
        return []

    def read(self, n=-1):
        self.reads += 1
        self.clk.t += self.gap
        return b"x"


def _slow_fetcher(clk, script, *, step, hosts, **kw):
    tried = []

    def opener(scheme, host, ip, port, timeout):
        tried.append((ip, timeout))
        clk.t += step
        if script is None:
            raise socket.timeout("black hole")
        return FakeConn(script, [], ip, host)
    return nf.make_fetcher(resolver=lambda h, p: hosts, opener=opener, clock=clk, **kw), tried


def test_a_body_sent_one_byte_at_a_time_ends_at_the_overall_deadline():
    clk = _Tick()
    slow = _SlowResponse(clk, 19)
    f, _ = _slow_fetcher(clk, [slow], step=0, hosts=["93.184.216.34"], deadline=60)
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/", "GET", {})
    assert e.value.code == "TIMEOUT" and "deadline" in str(e.value) and slow.reads <= 4


def test_every_chunk_waits_only_as_long_as_the_deadline_has_left():
    clk = _Tick()
    sock = _Sock()

    class Conn(FakeConn):
        sock = None

    Conn.sock = sock
    log = []

    def opener(scheme, host, ip, port, timeout):
        return Conn([FakeResponse(200, [], b"abc")], log, ip, host)
    clk.t = 0
    f = nf.make_fetcher(resolver=lambda h, p: ["93.184.216.34"], opener=opener, clock=clk, deadline=60)
    assert f("https://example.com/", "GET", {}).body == b"abc"
    assert sock.timeouts and all(0 < t <= 60 for t in sock.timeouts)


def test_many_unreachable_addresses_cannot_run_past_the_deadline():
    hosts = [f"93.184.216.{i}" for i in range(20, 40)]
    clk = _Tick()
    f, tried = _slow_fetcher(clk, None, step=25, hosts=hosts, deadline=40)
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/", "GET", {})
    assert e.value.code == "TIMEOUT" and "deadline" in str(e.value) and len(tried) == 2
    assert tried[0][1] == 20 and tried[1][1] == 15            # a later attempt never gets more time than the deadline has left
    f, tried = _slow_fetcher(_Tick(), None, step=0, hosts=hosts, deadline=1000)
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/", "GET", {})
    assert e.value.code == "TIMEOUT" and len(tried) == nf.MAX_ADDRESSES_TRIED


def test_the_deadline_is_checked_before_every_redirect_hop():
    clk = _Tick()
    f, tried = _slow_fetcher(clk, [FakeResponse(302, [("Location", "/b")], b""), FakeResponse(200, [], b"late")], step=70, hosts=["93.184.216.34"], deadline=60)
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/a", "GET", {})
    assert e.value.code == "TIMEOUT" and len(tried) == 1


def test_a_name_lookup_that_never_returns_ends_at_the_deadline():
    import threading
    import time
    release = threading.Event()

    def hang(host, port):
        release.wait(5)
        return ["93.184.216.34"]
    f = nf.make_fetcher(resolver=hang, opener=lambda *a: pytest.fail("no connection may be opened"), deadline=0.3)
    t0 = time.monotonic()
    try:
        with pytest.raises(nf.FetchError) as e:
            f("https://example.com/", "GET", {})
    finally:
        release.set()
    assert e.value.code == "TIMEOUT" and "deadline" in str(e.value) and time.monotonic() - t0 < 3


# ------------------------------------------------------------------------------------------------ real sockets: a peer that never stops sending

def _dribbling_server(prefix: bytes, body_bytes: int, gap: float):
    """A server on 127.0.0.1 that sends ``prefix`` and then ``body_bytes`` single bytes, ``gap`` seconds apart, and then waits."""
    import socketserver
    import threading
    import time

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            try:
                self.request.recv(4096)
                for b in prefix:
                    self.request.sendall(bytes([b]))
                    time.sleep(gap)
                for _ in range(body_bytes):
                    self.request.sendall(b"x")
                    time.sleep(gap)
                time.sleep(6)
            except OSError:
                pass

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = True
    srv = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _local_fetcher(srv, **kw):
    import http.client

    def opener(scheme, host, ip, port, timeout):
        return http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=timeout)
    return nf.make_fetcher(resolver=lambda h, p: ["93.184.216.34"], opener=opener, **kw)


def test_a_body_dribbled_one_byte_inside_the_read_timeout_ends_at_the_deadline_on_a_real_socket():
    import time
    srv = _dribbling_server(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\nConnection: close\r\n\r\n", 60, 0.15)
    try:
        f = _local_fetcher(srv, timeout=5, deadline=1.0)
        t0 = time.monotonic()
        with pytest.raises(nf.FetchError) as e:
            f("http://example.com/", "GET", {})
        assert e.value.code == "TIMEOUT" and "deadline" in str(e.value)
        assert time.monotonic() - t0 < 3.5
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_status_line_and_headers_dribbled_one_byte_at_a_time_end_at_the_deadline_on_a_real_socket():
    import time
    srv = _dribbling_server(b"HTTP/1.1 200 OK\r\nX-Padding: " + b"a" * 200 + b"\r\n\r\n", 0, 0.15)
    try:
        f = _local_fetcher(srv, timeout=5, deadline=1.0)
        t0 = time.monotonic()
        with pytest.raises(nf.FetchError) as e:
            f("http://example.com/", "GET", {})
        assert e.value.code == "TIMEOUT" and "deadline" in str(e.value)
        assert time.monotonic() - t0 < 3.5
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_connection_that_closes_before_the_announced_length_is_an_error_not_a_short_body():
    import socketserver
    import threading

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.recv(4096)
            self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\nConnection: close\r\n\r\nshort")
    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
    srv = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        f = _local_fetcher(srv, timeout=5, deadline=5)
        with pytest.raises(nf.FetchError) as e:
            f("http://example.com/", "GET", {})
        assert "IncompleteRead" in str(e.value)
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_whole_body_is_still_returned_on_a_real_socket():
    import socketserver
    import threading

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.recv(4096)
            self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello")
    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
    srv = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = _local_fetcher(srv, timeout=5, deadline=5)("http://example.com/", "GET", {})
        assert r.status == 200 and r.body == b"hello"
    finally:
        srv.shutdown()
        srv.server_close()


# ------------------------------------------------------------------------------------------------ the time that is left is all a connect may get

def test_a_connect_gets_only_the_time_that_is_left_even_when_less_than_a_second_remains():
    clk = _Tick()
    hosts = ["93.184.216.34", "93.184.216.35"]
    f, tried = _slow_fetcher(clk, None, step=39.5, hosts=hosts, deadline=40)
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/", "GET", {})
    assert e.value.code == "TIMEOUT" and len(tried) == 2
    assert tried[0][1] == 20 and tried[1][1] == pytest.approx(0.5)


def test_no_connection_is_opened_when_no_time_is_left():
    clk = _Tick()
    f, tried = _slow_fetcher(clk, None, step=0, hosts=["93.184.216.34"], deadline=60)
    clk.t = 0
    f2 = nf.make_fetcher(resolver=lambda h, p: ["93.184.216.34"], opener=lambda *a: pytest.fail("no connection may be opened"),
                         clock=clk, deadline=0)
    with pytest.raises(nf.FetchError) as e:
        f2("https://example.com/", "GET", {})
    assert e.value.code == "TIMEOUT"
    assert tried == []


def test_a_lookup_with_no_time_left_does_not_start_a_thread():
    def resolver(host, port):
        pytest.fail("the lookup must not start")
    with pytest.raises(nf.FetchError) as e:
        nf._resolve_within(resolver, "example.com", 443, 0)
    assert e.value.code == "TIMEOUT"
    with pytest.raises(nf.FetchError):
        nf._resolve_within(resolver, "example.com", 443, -3)


# ------------------------------------------------------------------------------------------------ name lookups that never answer

def test_stuck_name_lookups_are_capped_and_the_cap_is_given_back_when_they_end():
    import threading
    release = threading.Event()

    def hang(host, port):
        release.wait(20)
        return ["93.184.216.34"]
    stuck = nf.make_fetcher(resolver=hang, opener=lambda *a: pytest.fail("no connection may be opened"), deadline=0.2)
    codes, messages = [], []
    try:
        for n in range(nf.MAX_LOOKUPS + 1):
            with pytest.raises(nf.FetchError) as e:
                stuck(f"https://stuck{n}.example/", "GET", {})
            codes.append(e.value.code)
            messages.append(str(e.value))
        assert codes == ["TIMEOUT"] * (nf.MAX_LOOKUPS + 1)
        assert all("deadline" in m for m in messages[:nf.MAX_LOOKUPS])
        assert "still waiting" in messages[-1]                 # the cap was reached: no new thread was started
    finally:
        release.set()
    f, log = fetcher([FakeResponse(200, [], b"ok")])
    import time
    for _ in range(100):                                       # the stuck lookups end, their slots are free again
        try:
            assert f("https://example.com/", "GET", {}).body == b"ok"
            break
        except nf.FetchError:
            f, log = fetcher([FakeResponse(200, [], b"ok")])
            time.sleep(0.05)
    else:
        pytest.fail("the lookup slots were not given back")


# ------------------------------------------------------------------------------------------------ redirects handed back to the caller

def test_with_follow_redirects_off_a_redirect_answer_is_returned_as_it_is():
    f, log = fetcher([FakeResponse(302, [("Location", "https://other.example/x")], b"moved")], follow_redirects=False)
    r = f("https://example.com/a", "GET", {})
    assert r.status == 302 and r.headers["location"] == "https://other.example/x" and r.url == "https://example.com/a"
    assert len(log) == 1 and r.redirects == []
    f, log = fetcher([FakeResponse(302, [("Location", "https://other.example/x")], b""), FakeResponse(200, [], b"end")])
    assert f("https://example.com/a", "GET", {}).url == "https://other.example/x" and len(log) == 2


def test_one_call_can_ask_for_its_own_redirect_switch_and_a_shorter_deadline():
    f, log = fetcher([FakeResponse(302, [("Location", "https://other.example/x")], b"")])
    r = f("https://example.com/a", "GET", {}, follow_redirects=False)
    assert r.status == 302 and len(log) == 1
    clk = _Tick()
    f, tried = _slow_fetcher(clk, [FakeResponse(200, [], b"late")], step=7, hosts=["93.184.216.34"], deadline=60)
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/a", "GET", {}, deadline=5)
    assert e.value.code == "TIMEOUT"
    clk = _Tick()
    f, tried = _slow_fetcher(clk, [FakeResponse(200, [], b"late")], step=70, hosts=["93.184.216.34"], deadline=60)
    with pytest.raises(nf.FetchError) as e:                      # a call cannot make the deadline longer than the fetcher's own
        f("https://example.com/a", "GET", {}, deadline=1000)
    assert e.value.code == "TIMEOUT"


# ------------------------------------------------------------------------------------------------ a name handed to a third party

def test_a_name_is_resolved_once_and_every_address_has_to_be_public_before_it_is_handed_over():
    calls = []

    def many(host, port):
        calls.append(host)
        return ["93.184.216.34", "10.0.0.8"]
    assert "10.0.0.8" in nf.third_party_problem("https://mixed.example.com/x", resolver=many) and calls == ["mixed.example.com"]
    assert nf.third_party_problem("https://fine.example.com/x", resolver=lambda h, p: ["93.184.216.34", "2606:4700:4700::1111"]) is None
    assert nf.third_party_problem("https://93.184.216.34/x", resolver=lambda h, p: pytest.fail("an IP literal needs no lookup")) is None
    assert nf.third_party_problem("http://127.0.0.1/", resolver=lambda h, p: pytest.fail("no lookup"))
    assert nf.third_party_problem("ftp://example.com/", resolver=lambda h, p: pytest.fail("no lookup"))
    assert nf.third_party_problem("https://empty.example.com/", resolver=lambda h, p: [])


def test_a_lookup_that_does_not_answer_in_time_means_the_name_is_not_handed_over():
    import threading
    import time
    release = threading.Event()

    def hang(host, port):
        release.wait(5)
        return ["93.184.216.34"]
    t0 = time.monotonic()
    try:
        why = nf.third_party_problem("https://slow.example.com/", seconds=0.2, resolver=hang)
    finally:
        release.set()
    assert why and "TIMEOUT" in why and time.monotonic() - t0 < 3


def _missing_name(host, port):
    raise nf.FetchError(f"DNS failure for {host}", "DNS", socket.EAI_NONAME)


def test_a_name_that_does_not_exist_may_go_to_an_archive_service_and_nothing_else_may():
    url = "https://expired.example.com/story"
    assert nf.third_party_problem(url, resolver=_missing_name, allow_missing_name=True) is None
    assert nf.third_party_problem(url, resolver=_missing_name)                      # the reading proxy gets no name that does not exist
    assert nf.third_party_problem(url, resolver=_missing_name, allow_missing_name=False)
    fails = {
        "a temporary failure of the name server": lambda h, p: (_ for _ in ()).throw(nf.FetchError("again", "DNS", socket.EAI_AGAIN)),
        "a failure without a number": lambda h, p: (_ for _ in ()).throw(nf.FetchError("odd", "DNS")),
        "an empty answer": lambda h, p: [],
        "a timeout": lambda h, p: (_ for _ in ()).throw(nf.FetchError("slow", "TIMEOUT")),
        "a private address": lambda h, p: ["10.0.0.8"],
        "a mix with a private address": lambda h, p: ["93.184.216.34", "127.0.0.1"],
    }
    for what, resolver in fails.items():
        assert nf.third_party_problem(url, resolver=resolver, allow_missing_name=True), what


def test_a_host_name_that_cannot_be_encoded_is_refused_not_an_error(monkeypatch):
    def lookup(host, port, **kw):
        raise UnicodeError("label empty or too long")           # what the system lookup raises for such a name
    monkeypatch.setattr(nf._ng, "_getaddrinfo", lookup)
    why = nf.third_party_problem("https://ok.example.com/x", allow_missing_name=True)
    assert why and "cannot be resolved" in why
    monkeypatch.setattr(nf._ng, "_getaddrinfo", lambda *a, **k: pytest.fail("a name that cannot be encoded is not looked up"))
    for url in ("https://" + "a" * 70 + ".example.com/x", "https://bad..example.com/x", "https://xn--.example.com/x", "https://ex" + chr(0xFFFD) + "ample.example.com/x"):
        why = nf.third_party_problem(url, allow_missing_name=True)
        assert why and "cannot be encoded" in why, url


def test_the_resolver_error_number_is_kept_on_the_error(monkeypatch):
    def gone(host, port, **kw):
        raise socket.gaierror(socket.EAI_NONAME, "no such name")

    def again(host, port, **kw):
        raise socket.gaierror(socket.EAI_AGAIN, "try again")
    monkeypatch.setattr(nf._ng, "_getaddrinfo", gone)
    with pytest.raises(nf.FetchError) as e:
        nf._resolve("gone.example.com", 443)
    assert e.value.code == "DNS" and e.value.gai_errno == socket.EAI_NONAME
    monkeypatch.setattr(nf._ng, "_getaddrinfo", again)
    with pytest.raises(nf.FetchError) as e:
        nf._resolve("busy.example.com", 443)
    assert e.value.gai_errno == socket.EAI_AGAIN
    monkeypatch.setattr(nf._ng, "_getaddrinfo", gone)
    assert nf.third_party_problem("https://gone.example.com/x", allow_missing_name=True) is None


def test_a_body_is_never_returned_as_complete_when_the_deadline_timer_fired_during_the_read():
    log = []

    class DyingResponse(FakeResponse):
        def __init__(self, conn):
            super().__init__(200, [], b"partial body")
            self.conn, self.calls = conn, 0

        def read1(self, n=-1):
            self.calls += 1
            if self.calls == 1:
                return b"partial"
            self.conn.fnbf_fired.set()              # the timer closed the connection: the read ends with an empty answer (end of file)
            return b""

    class DyingConn(FakeConn):
        def getresponse(self):
            return DyingResponse(self)

    f = nf.make_fetcher(resolver=lambda h, p: ["93.184.216.34"], opener=lambda scheme, host, ip, port, timeout: DyingConn([], log, ip, host))
    with pytest.raises(nf.FetchError) as e:
        f("https://example.com/a", "GET", {})
    assert e.value.code == "TIMEOUT"


def test_a_body_that_stops_after_the_headers_of_a_connection_close_answer_ends_at_the_deadline_on_a_real_socket():
    """After the headers of a Connection: close answer the connection object no longer holds its socket (the response does), so the
    timer and the shrinking of the read timeout must be bound to the socket itself."""
    import time
    srv = _dribbling_server(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\nConnection: close\r\n\r\n", 0, 0.01)
    try:
        f = _local_fetcher(srv, timeout=5, deadline=1.0)
        t0 = time.monotonic()
        with pytest.raises(nf.FetchError) as e:
            f("http://example.com/", "GET", {})
        assert e.value.code == "TIMEOUT"
        assert time.monotonic() - t0 < 3.5
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_read_timeout_of_a_closing_answer_is_cut_to_the_time_left_before_every_read_on_a_real_socket():
    import socketserver
    import threading
    import time

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            try:
                self.request.recv(4096)
                self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\nConnection: close\r\n\r\n")
                time.sleep(0.8)
                self.request.sendall(b"x")
                time.sleep(6)
            except OSError:
                pass

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = True
    srv = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        f = _local_fetcher(srv, timeout=5, deadline=1.0)
        t0 = time.monotonic()
        with pytest.raises(nf.FetchError) as e:
            f("http://example.com/", "GET", {})
        assert e.value.code == "TIMEOUT"
        assert time.monotonic() - t0 < 1.5            # the second read may wait for the 0.2 s that are left, not for the 1 s the first read was given
    finally:
        srv.shutdown()
        srv.server_close()
