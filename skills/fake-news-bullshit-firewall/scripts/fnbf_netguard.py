"""fnbf_netguard - the one address guard that every FNBF network path goes through. Stdlib only.

Why one module: a fetch that checks the host name and then lets the HTTP library resolve it again can be
steered to an internal address (DNS rebinding), and a downloader that follows its own redirects can be
steered the same way. So the rule is enforced where the connection is made, not only where the URL is read:

  * a destination is allowed only if EVERY address its name resolves to is globally routable
    (`ipaddress.is_global`), and in addition 100.64.0.0/10 (carrier-grade NAT, tailnets), IPv4-mapped IPv6,
    NAT64, IPv4-compatible, 6to4 and Teredo forms are refused outright (see EXPLICIT_DENY);
  * the socket is connected to an address that was just checked (resolve once, connect to that address),
    and the peer address is checked again after the connect;
  * the guarded opener (`build_opener`) uses these connections for http and https, ignores proxy
    environment variables (a proxy would resolve the name where this code cannot see it) and re-checks
    every redirect hop at connect time;
  * a downloader that cannot be given a checked address (yt-dlp) is pointed at `GuardProxy`, a small local
    forward proxy that applies the same check to every CONNECT and every plain request it relays.

A refusal is `Refused` (an OSError). It is never retried and never turned into "allowed".
"""
from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import socketserver
import threading
import urllib.error
import urllib.parse
import urllib.request

# Ranges refused even where `is_global` is True or differs between Python versions.
EXPLICIT_DENY = tuple(ipaddress.ip_network(n) for n in (
    "100.64.0.0/10",    # carrier-grade NAT; also tailnet hosts and a cloud metadata address
    "::ffff:0:0/96",    # IPv4-mapped IPv6 (the embedded IPv4 address is never judged: the form itself is refused)
    "64:ff9b::/96",     # NAT64 well-known prefix
    "64:ff9b:1::/48",   # NAT64 local-use prefix
    "::/96",            # IPv4-compatible IPv6 (deprecated, embeds an IPv4 address)
    "2002::/16",        # 6to4 (embeds an IPv4 address)
    "2001::/32",        # Teredo (embeds an IPv4 address)
    "100::/64",         # discard-only prefix
))
ALLOWED_PORTS = (80, 443)   # the ports a public page or API is served on; None lifts the limit (tests with a loopback server)
NUMERIC_HOST = re.compile(r"^(0x[0-9a-f]*|[0-9]+)(\.(0x[0-9a-f]*|[0-9]+))*$", re.I)
_getaddrinfo = socket.getaddrinfo  # one patch point for tests; never replaced in production


class Refused(OSError):
    """The address guard refused a destination. Final: no retry, never read as 'allowed'."""


def ip_problem(addr) -> str | None:
    """Reason an IP address must not be contacted, or None when it is globally routable."""
    try:
        ip = addr if isinstance(addr, (ipaddress.IPv4Address, ipaddress.IPv6Address)) else ipaddress.ip_address(str(addr).split("%", 1)[0])
    except ValueError:
        return f"not an IP address: {str(addr)[:60]!r}"
    for net in EXPLICIT_DENY:
        if ip in net:
            return f"address {ip} is in {net} (shared, translation or tunnel range)"
    if not ip.is_global or ip.is_multicast:
        return f"non-public address {ip}"
    return None


def port_problem(port) -> str | None:
    if ALLOWED_PORTS is not None and port is not None and port not in ALLOWED_PORTS:
        return f"port {port} refused (only {', '.join(map(str, ALLOWED_PORTS))})"
    return None


def url_problem(url: str, *, dns: bool = False, check=None) -> str | None:
    """Reason a URL must not be fetched, or None. dns=False: pure string checks (scheme, credentials, host
    shape, IP literals). dns=True also resolves the name and applies `ip_problem` to every address."""
    check = check or ip_problem
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        return "empty or too long"
    if any(ord(c) < 33 or ord(c) == 127 for c in url.strip()):
        return "control characters or spaces in the URL"
    try:
        p = urllib.parse.urlsplit(url.strip())
        host, _port = (p.hostname or "").lower().rstrip("."), p.port     # "localhost." and "127.0.0.1." are the same hosts
    except ValueError:
        return "malformed URL"
    if p.scheme not in ("http", "https"):
        return f"scheme {p.scheme!r} refused (http and https only)"
    if p.username or p.password:
        return "credentials in the URL refused"
    if not host:
        return "no host"
    why = port_problem(_port)
    if why:
        return why
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        if "." not in host or host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
            return f"non-public host {host!r}"
        if NUMERIC_HOST.match(host):
            return f"non-canonical numeric host {host!r} refused"
        try:
            host.encode("idna").decode("idna")       # a label that cannot be encoded, or an xn-- label that cannot be decoded
        except UnicodeError:
            return "malformed URL (the host name cannot be encoded)"
    else:
        why = check(ip)
        if why:
            return why
        return None  # a public IP literal needs no DNS
    if dns:
        try:
            resolve_public(host, p.port or (443 if p.scheme == "https" else 80), check=check)
        except Refused as exc:
            return str(exc)
        except OSError as exc:
            return f"DNS failed: {exc}"
    return None


def same_address(a: str, b: str) -> bool:
    """True when two URLs name the same document: the same scheme, host, port, path and query (scheme and host in any case, the
    fragment is never sent). A robots.txt answer counts for a page only when it came from this address: an answer from
    another host, another scheme or a www. variant is the answer of another site."""
    try:
        pa, pb = urllib.parse.urlsplit(str(a).strip()), urllib.parse.urlsplit(str(b).strip())
        key = lambda p: (p.scheme.lower(), (p.hostname or "").lower().rstrip("."),   # noqa: E731
                         p.port or (443 if p.scheme.lower() == "https" else 80), p.path or "/", p.query)
        return key(pa) == key(pb)
    except ValueError:
        return False


def resolve_public(host: str, port: int, check=None) -> list:
    """[(family, type, proto, sockaddr)] for `host`, or Refused when ANY resolved address is not public."""
    check = check or ip_problem
    host = host.strip().strip("[]")
    infos = _getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    out = []
    for fam, typ, proto, _canon, sa in infos:
        why = check(sa[0])
        if why:
            raise Refused(f"{host} resolves to {why}")
        out.append((fam, typ, proto, sa))
    if not out:
        raise Refused(f"{host} has no address")
    return out


def guarded_create_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *, check=None):
    """socket.create_connection with the guard: resolve once, check all addresses, connect to a checked one,
    check the peer address again. Raises Refused for a refused destination, OSError for a network failure."""
    check = check or ip_problem
    host, port = address
    why = port_problem(port)
    if why:
        raise Refused(why)
    err: OSError | None = None
    for fam, typ, proto, sa in resolve_public(host, port, check=check):
        sock = socket.socket(fam, typ, proto)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sa)
            why = check(sock.getpeername()[0])
            if why:
                raise Refused(f"connected peer is {why}")
            return sock
        except Refused:
            sock.close()
            raise
        except OSError as exc:
            sock.close()
            err = exc
    raise err or OSError(f"cannot connect to {host}")


# --------------------------------------------------------------------------- urllib integration


class GuardedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = guarded_create_connection


class GuardedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = guarded_create_connection


class _GuardedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(GuardedHTTPConnection, req)


class _GuardedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(GuardedHTTPSConnection, req, context=self._context)


def build_opener(*handlers) -> urllib.request.OpenerDirector:
    """An opener whose connections go through the guard and that never uses proxy settings from the environment."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _GuardedHTTPHandler(), _GuardedHTTPSHandler(), *handlers)


def refusal_of(exc: BaseException) -> Refused | None:
    """The Refused behind a urllib/http error, if the guard caused it."""
    seen: set = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, Refused):
            return exc
        seen.add(id(exc))
        reason = getattr(exc, "reason", None)
        exc = reason if isinstance(reason, BaseException) else (exc.__cause__ or exc.__context__)
    return None


# --------------------------------------------------------------------------- local guard proxy (for yt-dlp)


class _ProxyHandler(socketserver.StreamRequestHandler):
    timeout = 120

    def _reply(self, code: int, reason: str, note: str = "") -> None:
        body = f"FNBF address guard: {note or reason}\n".encode("utf-8", "replace")
        head = f"HTTP/1.1 {code} {reason}\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
        try:
            self.wfile.write(head.encode("ascii") + body)
            self.wfile.flush()
        except OSError:
            pass

    def handle(self):
        srv: GuardProxy = self.server.guard  # type: ignore[attr-defined]
        try:
            line = self.rfile.readline(65537).decode("latin-1").strip()
            parts = line.split()
            if len(parts) != 3:
                return self._reply(400, "Bad Request")
            method, target, _ver = parts
            headers = []
            for _ in range(200):
                h = self.rfile.readline(65537)
                if h in (b"\r\n", b"\n", b""):
                    break
                headers.append(h)
            if method.upper() == "CONNECT":
                host, _, port = target.rpartition(":")
                if not host or not port.isdigit():
                    return self._reply(400, "Bad Request")
                first = b""
            else:
                u = urllib.parse.urlsplit(target)
                if u.scheme != "http" or not u.hostname:
                    return self._reply(400, "Bad Request", "only absolute http URLs and CONNECT are relayed")
                host, port = u.hostname, str(u.port or 80)
                path = (u.path or "/") + (("?" + u.query) if u.query else "")
                kept = [h for h in headers if not h.lower().startswith((b"proxy-", b"connection:"))]
                first = (f"{method} {path} HTTP/1.1\r\n".encode("ascii", "replace") + b"".join(kept) + b"Connection: close\r\n\r\n")
            try:
                upstream = guarded_create_connection((host, int(port)), 30, check=srv.check)
            except Refused as exc:
                srv.refused.append(str(exc))
                return self._reply(403, "Forbidden", str(exc))
            except OSError as exc:
                return self._reply(502, "Bad Gateway", f"{type(exc).__name__}")
            with upstream:
                if method.upper() == "CONNECT":
                    self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    self.wfile.flush()
                else:
                    upstream.sendall(first)
                self._pump(upstream)
        except OSError:
            return

    def _pump(self, upstream: socket.socket) -> None:
        def down():
            try:
                while True:
                    d = upstream.recv(65536)
                    if not d:
                        break
                    self.wfile.write(d)
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                try:
                    self.connection.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        t = threading.Thread(target=down, daemon=True)
        t.start()
        try:
            while True:
                d = self.rfile.read1(65536)
                if not d:
                    break
                upstream.sendall(d)
        except OSError:
            pass
        try:
            upstream.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        t.join(timeout=self.timeout)


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class GuardProxy:
    """A loopback-only forward proxy that applies the address guard to every destination it relays.
    `refused` collects the reasons, so the caller can tell a guard refusal from a network failure."""

    def __init__(self, check=None):
        self.check = check or ip_problem
        self.refused: list[str] = []
        self._srv: _Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> "GuardProxy":
        self._srv = _Server(("127.0.0.1", 0), _ProxyHandler)
        self._srv.guard = self  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        self._thread.start()
        return self

    @property
    def url(self) -> str:
        assert self._srv is not None, "start() first"
        return f"http://127.0.0.1:{self._srv.server_address[1]}"

    def stop(self) -> None:
        if self._srv is not None:
            self._srv.shutdown()
            self._srv.server_close()
            self._srv = None

    def __enter__(self) -> "GuardProxy":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()
