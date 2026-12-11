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
    and one overall deadline covers the name lookup, every address tried, every redirect hop, the status line and headers
    and every read of the body: before each connect and each read the socket gets only the time that is left, and a timer
    closes the connection at the deadline, so a peer that sends one byte just inside the timeout cannot keep a call alive;
  * the number of name lookups that are still waiting is capped, so names that never answer cannot pile up threads;
  * with follow_redirects=False a 3xx answer is returned as it is and the caller walks the chain itself;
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
MAX_LOOKUPS = 8                  # name lookups that may still be waiting at one time (a lookup cannot be cancelled)
_LOOKUP_SLOTS = threading.BoundedSemaphore(MAX_LOOKUPS)
CHUNK = 65536
ALLOWED_PORTS = _ng.ALLOWED_PORTS      # information only: the rule is enforced in fnbf_netguard.port_problem
ALLOWED_METHODS = ("GET", "HEAD")
DROPPED_HEADERS = ("cookie", "authorization", "proxy-authorization", "host", "content-length")



class FetchError(Exception):
    """A transport failure. ``code`` is one of TIMEOUT, DNS, CONNECT, TLS, TOO_MANY_REDIRECTS, BAD_RESPONSE."""

    def __init__(self, message: str, code: str = "CONNECT", gai_errno: int | None = None):
        super().__init__(message)
        self.code = code
        self.gai_errno = gai_errno          # the resolver's own error number for a DNS failure (socket.EAI_NONAME: no such name)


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
        raise FetchError(f"DNS failure for {host}: {exc}", "DNS", exc.errno) from None
    except UnicodeError:
        raise FetchError("host name cannot be encoded", "DNS") from None
    out: list[str] = []
    for info in infos:
        addr = info[4][0]
        if addr not in out:
            out.append(addr)
    return out


def _resolve_within(resolve, host: str, port: int, seconds: float) -> list[str]:
    """Run the name lookup, but stop waiting for it when the overall deadline has passed. A lookup cannot be cancelled, so the
    ones that are still waiting are counted: when MAX_LOOKUPS of them are stuck, a new lookup is refused with a timeout status
    instead of starting one more thread."""
    if seconds <= 0:
        raise FetchError(f"overall deadline reached before looking up {host}", "TIMEOUT")
    if not _LOOKUP_SLOTS.acquire(blocking=False):
        raise FetchError(f"{MAX_LOOKUPS} name lookups are still waiting for an answer: not looking up {host}", "TIMEOUT")
    box: dict = {}

    def work():
        try:
            box["addrs"] = resolve(host, port)
        except BaseException as exc:  # noqa: BLE001 - handed to the caller below, nothing is lost
            box["exc"] = exc
        finally:
            _LOOKUP_SLOTS.release()
    try:
        t = threading.Thread(target=work, daemon=True)
        t.start()
    except BaseException:
        _LOOKUP_SLOTS.release()
        raise
    t.join(seconds)
    if t.is_alive():
        raise FetchError(f"overall deadline reached while looking up {host}", "TIMEOUT")
    if "exc" in box:
        raise box["exc"]
    return box["addrs"]


def third_party_problem(url: str, seconds: float = 10.0, resolver=None, allow_missing_name: bool = False) -> str | None:
    """Why an address must not be handed to a third party (an archive service, a reading proxy), or None. The string rules of
    the guard first; then the name is resolved once, here, and every address it gives has to be public. It fails closed: a name
    that points at a private address, a lookup that timed out or could not start (the cap of lookups in flight), a temporary
    failure of the name server, an empty answer and a host name that cannot be encoded all refuse. The one lookup failure that
    is not a refusal, with ``allow_missing_name`` (an archive lookup, which is what a dead site is for), is a definite "this
    name does not exist" (NXDOMAIN, socket.EAI_NONAME); nothing is ever fetched from such a name directly. The lookup is bounded
    by ``seconds`` and counted with the other lookups that are still waiting."""
    why = _ng.url_problem(url)
    if why:
        return why
    p = urllib.parse.urlsplit(url.strip())
    host = p.hostname or ""
    try:
        ipaddress.ip_address(host)
        return None                                    # an IP literal was judged as written
    except ValueError:
        pass
    try:
        host = host.encode("idna").decode("ascii") if not host.isascii() else host
    except UnicodeError:
        return "host name cannot be encoded"
    try:
        addrs = _resolve_within(resolver or _resolve, host, p.port or (443 if p.scheme == "https" else 80), seconds)
    except FetchError as exc:
        if allow_missing_name and exc.code == "DNS" and exc.gai_errno == socket.EAI_NONAME:
            return None
        return f"{host} cannot be resolved here ({exc.code}), so it cannot be shown to be a public address"
    if not addrs:
        return f"{host} has no address"
    for a in addrs:
        bad = address_problem(a)
        if bad:
            return f"{host}: {bad}"
    return None


def _open(scheme: str, host: str, ip: str, port: int, timeout: float):
    """One connection to an already-checked address. SNI and Host stay the original host name. The socket is attached to the
    connection before the TLS handshake starts, so the deadline timer of http_get can close it while a peer dribbles the
    handshake; a connection whose deadline timer fired while it was connecting is closed at once."""
    def gone(conn, sock):
        fired = getattr(conn, "fnbf_fired", None)
        if fired is not None and fired.is_set():
            sock.close()
            raise socket.timeout("overall deadline reached while connecting")

    if scheme == "https":
        conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=ssl.create_default_context())

        def connect(conn=conn):
            sock = _ng.guarded_create_connection((ip, port), conn.timeout)
            gone(conn, sock)
            conn.sock = conn._context.wrap_socket(sock, server_hostname=host, do_handshake_on_connect=False)
            gone(conn, conn.sock)
            conn.sock.do_handshake()
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)

        def connect(conn=conn):
            sock = _ng.guarded_create_connection((ip, port), conn.timeout)
            gone(conn, sock)
            conn.sock = sock
    conn.connect = connect
    return conn


def _socket_of(conn):
    """The socket of a connection. After the headers of an answer that closes the connection (a `Connection: close` body) the
    connection object lets go of its socket and the response holds it, so the socket is remembered when the request is sent."""
    return getattr(conn, "fnbf_sock", None) or getattr(conn, "sock", None)


def _watch(conn, seconds: float, fired: threading.Event) -> threading.Timer:
    """Close the connection when the overall deadline passes. A blocking read cannot be interrupted any other way, and every
    single read of a dribbling peer would otherwise get a fresh timeout."""
    def fire():
        fired.set()
        sock = _socket_of(conn)
        if sock is None:
            return
        for step in (lambda: sock.shutdown(socket.SHUT_RDWR), sock.close):
            try:
                step()
            except Exception:  # noqa: BLE001 - the socket may be closed already, or a stand-in without these calls
                pass
    t = threading.Timer(max(seconds, 0.0), fire)
    t.daemon = True
    t.start()
    return t


def _shrink(conn, deadline_at: float, clock) -> float:
    """Give the socket only the time that is left before the next read. Returns the time left (<= 0 when it has run out)."""
    left = deadline_at - clock()
    sock = _socket_of(conn)
    if sock is not None and left > 0:
        try:
            sock.settimeout(left)
        except (OSError, ValueError, AttributeError):
            pass
    return left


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


def _read_body(resp, conn, max_bytes: int, deadline_at: float, clock, host: str, fired: threading.Event) -> bytes:
    """Read at most max_bytes + 1 bytes. Each read is one receive (read1) that may wait only as long as the overall deadline
    has left, and the deadline is looked at after every read: a peer that sends one byte just inside the timeout cannot
    keep the call alive. A read that ends because the deadline timer closed the connection is a timeout, not a short body."""
    read = getattr(resp, "read1", None) or resp.read
    chunks, total = [], 0
    while total <= max_bytes:
        if _shrink(conn, deadline_at, clock) <= 0 or fired.is_set():
            raise FetchError(f"overall deadline reached while reading {host}", "TIMEOUT")
        chunk = read(min(CHUNK, max_bytes + 1 - total))
        if fired.is_set():
            raise FetchError(f"overall deadline reached while reading {host}", "TIMEOUT")
        if not chunk:
            if getattr(resp, "length", None):                 # the peer closed before the announced length
                raise http.client.IncompleteRead(b"".join(chunks), resp.length)
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


USER_AGENT = "Mozilla/5.0 (compatible; FNBF/0.4; read-only fact check; +https://github.com/GameOwerMedia/fake-news-bullshit-firewall)"


def make_fetcher(*, timeout: float = DEFAULT_TIMEOUT, max_bytes: int = DEFAULT_MAX_BYTES,
                 max_redirects: int = DEFAULT_MAX_REDIRECTS, follow_redirects: bool = True,
                 deadline: float = DEFAULT_DEADLINE, clock=time.monotonic, resolver=None, opener=None):
    """Build an ``http_get`` function. ``deadline`` is the limit for the whole call, redirects included. With
    ``follow_redirects=False`` a 3xx answer is returned as it is (the caller walks the chain and checks every hop itself).
    A call may ask for the same two things for itself (``http_get(url, follow_redirects=False, deadline=12.5)``): a caller that
    shares one deadline between several requests passes what is left of it, and can only make the deadline shorter.
    ``clock``, ``resolver`` and ``opener`` exist for tests."""
    resolve = resolver or _resolve
    open_conn = opener or _open
    follow_redirects_default, global_deadline = follow_redirects, deadline

    def http_get(url: str, method: str = "GET", headers: dict | None = None, follow_redirects: bool | None = None,
                 deadline: float | None = None) -> Response:
        follow = follow_redirects_default if follow_redirects is None else bool(follow_redirects)
        limit = global_deadline if deadline is None else min(global_deadline, float(deadline))
        method = (method or "GET").upper()
        if method not in ALLOWED_METHODS:
            raise Refused(f"method {method} is not allowed (GET and HEAD only)")
        hdrs = {k: str(v) for k, v in (headers or {}).items() if k.lower() not in DROPPED_HEADERS}
        hdrs.setdefault("User-Agent", USER_AGENT)         # the research engine calls http_get(url) with no headers
        hdrs.setdefault("Accept-Encoding", "gzip")
        hdrs.setdefault("Connection", "close")
        deadline_at = clock() + limit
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
            conn, last_err, timer, fired = None, None, None, threading.Event()
            try:
                for a in addrs[:MAX_ADDRESSES_TRIED]:
                    left = deadline_at - clock()
                    if left <= 0:                 # nothing is connected with no time left
                        raise FetchError(f"overall deadline reached while connecting to {host}", "TIMEOUT")
                    fired = threading.Event()
                    try:
                        conn = open_conn(p.scheme, host, a, port, min(timeout, left))
                        conn.fnbf_fired = fired
                        left = deadline_at - clock()
                        if left <= 0:
                            raise socket.timeout("overall deadline reached")
                        timer = _watch(conn, left, fired)
                        conn.request(method, path, headers=hdrs)
                        conn.fnbf_sock = getattr(conn, "sock", None)       # kept: the connection drops it after the headers of a closing answer
                        _shrink(conn, deadline_at, clock)
                        resp = conn.getresponse()
                        break
                    except _ng.Refused as exc:        # the peer re-check after the connect
                        raise Refused(f"{host}: {exc}") from None
                    except socket.timeout:
                        last_err = FetchError(f"timeout contacting {host}", "TIMEOUT")
                    except ssl.SSLError as exc:
                        last_err = FetchError(f"TLS failure for {host}: {str(exc)[:80]}", "TLS")
                    except (OSError, http.client.HTTPException, ValueError) as exc:
                        last_err = FetchError(f"{type(exc).__name__} contacting {host}: {str(exc)[:80]}", "CONNECT")
                    if fired.is_set():
                        last_err = FetchError(f"overall deadline reached while contacting {host}", "TIMEOUT")
                    if timer is not None:
                        timer.cancel()
                        timer = None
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
                    if follow and status in (301, 302, 303, 307, 308) and rh.get("location"):
                        nxt = urllib.parse.urljoin(current, rh["location"])
                        if p.scheme == "https" and urllib.parse.urlsplit(nxt).scheme.lower() == "http":
                            raise Refused("redirect downgrade from https to http is refused")
                        chain.append(current)
                        current = nxt
                        continue
                    raw = b"" if method == "HEAD" else _read_body(resp, conn, max_bytes, deadline_at, clock, host, fired)
                except FetchError:                    # Refused (guard, downgrade) must stay what it is, not become "reading"
                    raise
                except socket.timeout:
                    raise FetchError(f"timeout reading {host}", "TIMEOUT") from None
                except (OSError, http.client.HTTPException, ValueError) as exc:
                    if fired.is_set():
                        raise FetchError(f"overall deadline reached while reading {host}", "TIMEOUT") from None
                    raise FetchError(f"{type(exc).__name__} reading {host}: {str(exc)[:80]}", "CONNECT") from None
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass
            finally:
                if timer is not None:
                    timer.cancel()
            body, cut = _decode_body(raw[:max_bytes + 1], rh.get("content-encoding", ""), max_bytes)
            return Response(status, rh, body, current, cut or len(raw) > max_bytes, chain)
        raise FetchError("too many redirects", "TOO_MANY_REDIRECTS")

    return http_get
