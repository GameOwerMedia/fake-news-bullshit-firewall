"""fnbf_netfetch - the fetcher that fnbf_handles, fnbf_reach and fnbf_research call (stdlib only).

There is ONE address guard in FNBF: fnbf_netguard.py. This file is the response-shaping layer on top of it:
it implements the ``http_get(url, method="GET", headers=None) -> response`` contract that the new modules use,
and every rule about addresses, ports and connecting (resolve once, connect to the checked address, check the
peer again) comes from fnbf_netguard, not from a second copy. The `resolver` and `opener` arguments of
`make_fetcher` exist for the offline tests only.

The contract of a fetcher
    http_get(url, method="GET", headers=None) -> object with
        .status     int, final HTTP status
        .headers    mapping of response headers (names case-insensitive)
        .body       bytes (at most the fetcher's own cap)
        .url        final URL after redirects
        .truncated  bool, True when the body was cut at the cap
    It raises FetchError (or a subclass) on a transport failure and Refused when its address guard
    refuses a destination (a private address, a refused redirect hop). Refused is final.

What this reference fetcher guarantees
  * http and https only, ports 80 and 443 only, no credentials in the URL;
  * every resolved address must be globally routable (loopback, private, link-local, carrier-grade
    NAT 100.64/10, multicast, reserved, and IPv4 embedded in IPv4-mapped, NAT64 and 6to4 IPv6 are
    judged by the embedded IPv4); the socket connects to the address that was checked, so DNS cannot
    change between check and connect; every redirect hop goes through the same check;
  * proxy environment variables are ignored, no cookie jar, caller-supplied Cookie, Authorization and
    Proxy-Authorization headers are dropped;
  * response size is capped (compressed and decompressed), redirects are capped, every socket operation has a timeout,
    and one overall deadline covers the name lookup, every address tried, every redirect hop and every chunk of the body,
    so a body that is sent one byte at a time cannot run for hours;
  * only GET and HEAD.
"""
from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import ssl
import sys
import threading
import time
import urllib.parse
import zlib
from dataclasses import dataclass, field

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:          # lets "python -I fnbf_reach.py" find fnbf_netguard
    sys.path.insert(0, _HERE)
import fnbf_netguard as _ng

__all__ = ["FetchError", "Refused", "Response", "make_fetcher", "address_problem", "url_problem"]

DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_BYTES = 2_000_000
DEFAULT_MAX_REDIRECTS = 5
DEFAULT_DEADLINE = 60.0
MAX_ADDRESSES_TRIED = 3          # of the checked addresses of one host, so many black-holed records cannot stretch one hop
CHUNK = 65536
ALLOWED_PORTS = _ng.ALLOWED_PORTS      # information only: the rule is enforced in fnbf_netguard.port_problem
ALLOWED_METHODS = ("GET", "HEAD")
DROPPED_HEADERS = ("cookie", "authorization", "proxy-authorization", "host", "content-length")



class FetchError(Exception):
    """A transport failure. ``code`` is one of TIMEOUT, DNS, CONNECT, TLS, TOO_MANY_REDIRECTS, BAD_RESPONSE."""

    def __init__(self, message: str, code: str = "CONNECT"):
        super().__init__(message)
        self.code = code


class Refused(FetchError, _ng.Refused):
    """The address guard refused the destination. Final: never read it as 'no answer'."""

    def __init__(self, message: str):
        FetchError.__init__(self, message, "REFUSED_BY_GUARD")


@dataclass
class Response:
    status: int
    headers: dict
    body: bytes
    url: str
    truncated: bool = False
    redirects: list = field(default_factory=list)


def address_problem(addr: str) -> str | None:
    """Why an address must not be contacted, or None when it is globally routable (the one rule: fnbf_netguard)."""
    return _ng.ip_problem(addr)


def url_problem(url: str) -> str | None:
    """String-level checks only (no DNS)."""
    if not isinstance(url, str) or not url or len(url) > 2048:
        return "empty or over-long URL"
    if any(ord(c) < 33 or ord(c) == 127 for c in url):
        return "control characters or spaces in the URL"
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
    except ValueError:
        return "malformed URL"
    if p.scheme not in ("http", "https"):
        return f"scheme {p.scheme or '(none)'!r} is not allowed"
    if not p.hostname:
        return "no host in the URL"
    if p.username is not None or p.password is not None:
        return "credentials in the URL are not allowed"
    return _ng.url_problem(url)       # ports, host shape, IP literals: the same rule as every other FNBF fetch


def _resolve(host: str, port: int) -> list[str]:
    try:
        infos = _ng._getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError(f"DNS failure for {host}: {exc}", "DNS") from None
    except UnicodeError:
        raise FetchError("host name cannot be encoded", "DNS") from None
    out: list[str] = []
    for info in infos:
        addr = info[4][0]
        if addr not in out:
            out.append(addr)
    return out


def _resolve_within(resolve, host: str, port: int, seconds: float) -> list[str]:
    """Run the name lookup, but stop waiting for it when the overall deadline has passed (the lookup thread is a daemon)."""
    box: dict = {}

    def work():
        try:
            box["addrs"] = resolve(host, port)
        except BaseException as exc:  # noqa: BLE001 - handed to the caller below, nothing is lost
            box["exc"] = exc
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(max(0.05, seconds))
    if t.is_alive():
        raise FetchError(f"overall deadline reached while looking up {host}", "TIMEOUT")
    if "exc" in box:
        raise box["exc"]
    return box["addrs"]


def _open(scheme: str, host: str, ip: str, port: int, timeout: float):
    """One connection to an already-checked address. SNI and Host stay the original host name."""
    if scheme == "https":
        conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=ssl.create_default_context())

        def connect(conn=conn):
            sock = _ng.guarded_create_connection((ip, port), conn.timeout)
            conn.sock = conn._context.wrap_socket(sock, server_hostname=host)
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)

        def connect(conn=conn):
            conn.sock = _ng.guarded_create_connection((ip, port), conn.timeout)
    conn.connect = connect
    return conn


def _decode_body(raw: bytes, encoding: str, max_bytes: int) -> tuple[bytes, bool]:
    enc = (encoding or "").lower().strip()
    if enc in ("", "identity"):
        return raw[:max_bytes], len(raw) > max_bytes
    if enc in ("gzip", "x-gzip", "deflate"):
        wbits = 16 + zlib.MAX_WBITS if "gzip" in enc else zlib.MAX_WBITS
        try:
            d = zlib.decompressobj(wbits)
            out = d.decompress(raw, max_bytes + 1)
        except zlib.error:
            raise FetchError("undecodable compressed body", "BAD_RESPONSE") from None
        return out[:max_bytes], len(out) > max_bytes or bool(d.unconsumed_tail)
    raise FetchError(f"unsupported content-encoding {enc!r}", "BAD_RESPONSE")


def _read_body(resp, conn, max_bytes: int, deadline_at: float, clock, host: str) -> bytes:
    """Read at most max_bytes + 1 bytes in chunks. Every chunk may wait only as long as the overall deadline has left,
    and the read is given up when the deadline passes (a body that is sent one byte at a time)."""
    chunks, total = [], 0
    while total <= max_bytes:
        left = deadline_at - clock()
        if left <= 0:
            raise FetchError(f"overall deadline reached while reading {host}", "TIMEOUT")
        sock = getattr(conn, "sock", None)
        if sock is not None:
            try:
                sock.settimeout(left)
            except (OSError, ValueError):
                pass
        chunk = resp.read(min(CHUNK, max_bytes + 1 - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


USER_AGENT = "Mozilla/5.0 (compatible; FNBF/0.4; read-only fact check; +https://github.com/GameOwerMedia/fake-news-bullshit-firewall)"


def make_fetcher(*, timeout: float = DEFAULT_TIMEOUT, max_bytes: int = DEFAULT_MAX_BYTES,
                 max_redirects: int = DEFAULT_MAX_REDIRECTS, deadline: float = DEFAULT_DEADLINE, clock=time.monotonic,
                 resolver=None, opener=None):
    """Build an ``http_get`` function. ``deadline`` is the limit for the whole call, redirects included.
    ``clock``, ``resolver`` and ``opener`` exist for tests."""
    resolve = resolver or _resolve
    open_conn = opener or _open

    def http_get(url: str, method: str = "GET", headers: dict | None = None) -> Response:
        method = (method or "GET").upper()
        if method not in ALLOWED_METHODS:
            raise Refused(f"method {method} is not allowed (GET and HEAD only)")
        hdrs = {k: str(v) for k, v in (headers or {}).items() if k.lower() not in DROPPED_HEADERS}
        hdrs.setdefault("User-Agent", USER_AGENT)         # the research engine calls http_get(url) with no headers
        hdrs.setdefault("Accept-Encoding", "gzip")
        hdrs.setdefault("Connection", "close")
        deadline_at = clock() + deadline
        current, chain = url, []
        for _hop in range(max_redirects + 1):
            if clock() > deadline_at:
                raise FetchError("overall deadline reached before the next request", "TIMEOUT")
            why = url_problem(current)
            if why:
                raise Refused(why)
            p = urllib.parse.urlsplit(current)
            try:
                host = p.hostname.encode("idna").decode("ascii") if not p.hostname.isascii() else p.hostname
            except UnicodeError:
                raise Refused("host name cannot be encoded") from None
            port = p.port or (443 if p.scheme == "https" else 80)
            try:                                  # an IP literal is judged as written, without asking DNS
                addrs = [str(ipaddress.ip_address(host))]
            except ValueError:
                addrs = _resolve_within(resolve, host, port, deadline_at - clock())
            if not addrs:
                raise FetchError(f"no address for {host}", "DNS")
            for a in addrs:                       # every resolved address must be public
                bad = address_problem(a)
                if bad:
                    raise Refused(f"{host}: {bad}")
            # http.client writes the request line as ASCII: percent-encode what is not (already-encoded %XX stays as it is)
            path = urllib.parse.quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if p.query:
                path += "?" + urllib.parse.quote(p.query, safe="%:@!$&'()*+,;=-._~/?")
            conn, last_err = None, None
            for a in addrs[:MAX_ADDRESSES_TRIED]:
                if clock() > deadline_at:
                    raise FetchError(f"overall deadline reached while connecting to {host}", "TIMEOUT")
                try:
                    conn = open_conn(p.scheme, host, a, port, min(timeout, max(1.0, deadline_at - clock())))
                    conn.request(method, path, headers=hdrs)
                    resp = conn.getresponse()
                    break
                except _ng.Refused as exc:        # the peer re-check after the connect
                    raise Refused(f"{host}: {exc}") from None
                except socket.timeout:
                    last_err = FetchError(f"timeout contacting {host}", "TIMEOUT")
                except ssl.SSLError as exc:
                    last_err = FetchError(f"TLS failure for {host}: {str(exc)[:80]}", "TLS")
                except (OSError, http.client.HTTPException) as exc:
                    last_err = FetchError(f"{type(exc).__name__} contacting {host}: {str(exc)[:80]}", "CONNECT")
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                conn = None
            else:
                raise last_err or FetchError(f"could not connect to {host}", "CONNECT")
            try:
                status = resp.status
                rh = {}
                for k, v in resp.getheaders():
                    k = k.lower()
                    rh[k] = f"{rh[k]}, {v}" if k in rh else v
                if status in (301, 302, 303, 307, 308) and rh.get("location"):
                    nxt = urllib.parse.urljoin(current, rh["location"])
                    if p.scheme == "https" and urllib.parse.urlsplit(nxt).scheme.lower() == "http":
                        raise Refused("redirect downgrade from https to http is refused")
                    chain.append(current)
                    current = nxt
                    continue
                raw = b"" if method == "HEAD" else _read_body(resp, conn, max_bytes, deadline_at, clock, host)
            except FetchError:                    # Refused (guard, downgrade) must stay what it is, not become "reading"
                raise
            except socket.timeout:
                raise FetchError(f"timeout reading {host}", "TIMEOUT") from None
            except (OSError, http.client.HTTPException) as exc:
                raise FetchError(f"{type(exc).__name__} reading {host}: {str(exc)[:80]}", "CONNECT") from None
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
            body, cut = _decode_body(raw[:max_bytes + 1], rh.get("content-encoding", ""), max_bytes)
            return Response(status, rh, body, current, cut or len(raw) > max_bytes, chain)
        raise FetchError("too many redirects", "TOO_MANY_REDIRECTS")

    return http_get
