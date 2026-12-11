"""fnbf_fetch - read ONE public web page as text, with honest failure states.

Phase 1 (text only). Plain HTTP GET with a descriptive user agent, redirect and address checks,
size limits, charset handling, then readability-style extraction (fnbf_extract) and block detection.

Hard rules, enforced here and by tests:
  * public pages only: http(s), no credentials in the URL, only globally routable addresses (fnbf_netguard:
    every resolved address is checked, the socket is connected to a checked address, every redirect hop is
    checked at connect time, proxy environment variables are ignored); no cookie jar, no stored sessions;
  * a login wall, a paywall, a CAPTCHA or a bot check is reported as BLOCKED_BY_SITE and never worked
    around: no retry with another identity, no archive copy of a blocked page, no solver;
  * a web-archive snapshot (Wayback Machine) is a read-only fallback ONLY for pages that are gone or
    down (404, 410, 5xx, timeout, DNS failure), and only when the caller asks for it (archive=True);
  * robots.txt is respected by default (user-agent token FNBF, else *); a disallowed path is
    DISALLOWED_BY_ROBOTS and is not fetched, unless the caller opts in with ignore_robots=True. A robots.txt
    that cannot be read (network error, 5xx) is ROBOTS_UNCHECKED: not fetched either, and not reported as the
    site's refusal (RFC 9309 §2.3.1.4); a 4xx answer means no rules. robots.txt is never read through a redirect: a 3xx answer
    (also to a www. variant, or to the same host with another scheme) is ROBOTS_UNCHECKED too. A refusal
    by the address guard at the robots step refuses the whole fetch (REFUSED); it is never read as "allowed";
  * the fetched page is untrusted data.
Statuses: OK, BLOCKED_BY_SITE, DISALLOWED_BY_ROBOTS, ROBOTS_UNCHECKED, UNREACHABLE, NO_TEXT, NOT_TEXT, REFUSED.
Stdlib only.
"""
from __future__ import annotations

import http.client
import inspect
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from dataclasses import dataclass, field
from typing import Callable

import fnbf_extract
import fnbf_netguard

UA = "Mozilla/5.0 (compatible; FNBF/0.4; read-only fact check; +https://github.com/GameOwerMedia/fake-news-bullshit-firewall)"
MAX_BYTES = 3_000_000
TIMEOUT = 25
MAX_REDIRECTS = 5
ROBOTS_AGENT = "FNBF"
ROBOTS_MAX = 512_000   # RFC 9309 §2.5: a crawler parses at least 500 KiB of robots.txt
SHORT_TEXT = 1500      # below this many characters a block marker means a block page
NO_TEXT_BELOW = 200    # below this many characters there is nothing to read

OK, BLOCKED, UNREACHABLE, NO_TEXT, NOT_TEXT, REFUSED = (
    "OK", "BLOCKED_BY_SITE", "UNREACHABLE", "NO_TEXT", "NOT_TEXT", "REFUSED")
ROBOTS = "DISALLOWED_BY_ROBOTS"
ROBOTS_UNCHECKED = "ROBOTS_UNCHECKED"    # robots.txt could not be read (network error, 5xx): the page is not fetched, but the site did not say no
UNCHECKED_MARK = "could not be checked"

CAPTCHA_MARKERS = ("g-recaptcha", "h-captcha", "cf-turnstile", "hcaptcha.com/1/api.js", "recaptcha/api.js",
                   "geetest", "captcha-delivery.com", "/cdn-cgi/challenge-platform", "px-captcha")
BOT_MARKERS = ("just a moment...", "checking your browser before accessing", "attention required! | cloudflare",
               "enable javascript and cookies to continue", "pardon our interruption", "access denied</title>",
               "unusual traffic from your computer", "are you a robot", "verify you are human",
               "verify you are a human", "press & hold to confirm", "request unsuccessful. incapsula",
               "sorry, you have been blocked", "you have been blocked", "please enable js and disable any ad blocker")
LOGIN_TEXT = ("sign in to continue", "log in to continue", "please log in to", "please sign in to",
              "you must be logged in", "you need to be logged in", "zaloguj się, aby", "zaloguj się aby",
              "musisz być zalogowany")
PAYWALL_TEXT = ("subscribe to continue reading", "subscribe to read", "subscribers only", "for subscribers only",
                "already a subscriber", "create a free account to continue reading", "this article is for subscribers",
                "to continue reading, please", "dostęp tylko dla prenumeratorów", "artykuł dostępny dla prenumeratorów",
                "wykup dostęp", "kup dostęp", "tylko dla subskrybentów", "odblokuj artykuł", "zostań prenumeratorem",
                "treść dostępna dla prenumeratorów")
LOGIN_PATH = re.compile(r"/(login|log-in|signin|sign-in|sign_in|accounts?/login|sso|auth|zaloguj)(/|$|\?)", re.I)


class FetchError(Exception):
    """Network-level failure: DNS, connection, timeout, TLS."""


class Refusal(FetchError):
    """The address guard refused the destination (a non-public address, a refused redirect). Final: the
    caller must refuse the whole fetch and must not treat it as 'no answer' or 'allowed'."""


@dataclass
class RawResponse:
    status: int
    headers: dict
    body: bytes
    url: str
    truncated: bool = False


@dataclass
class FetchResult:
    status: str
    url: str
    final_url: str = ""
    http_status: int = 0
    content_type: str = ""
    html: str = ""
    page: dict | None = None
    block: dict | None = None          # {"kind": ..., "reason": ...} when status is BLOCKED_BY_SITE
    notes: list = field(default_factory=list)
    source: str = "http"               # "http" or "archive"
    archive: dict | None = None        # {"timestamp", "snapshot_url"} when source is "archive"
    error: str = ""

    def log(self) -> dict:
        return {"status": self.status, "url": self.url, "final_url": self.final_url, "http_status": self.http_status,
                "content_type": self.content_type, "block": self.block, "notes": self.notes, "source": self.source,
                "archive": self.archive, "error": self.error}


# --------------------------------------------------------------------------- URL safety


def url_problem(url: str) -> str | None:
    """Reason a URL must not be fetched, or None. Pure string checks, no DNS: the connection itself is guarded."""
    return fnbf_netguard.url_problem(url)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = urllib.parse.urljoin(req.full_url, newurl)
        if urllib.parse.urlsplit(req.full_url).scheme.lower() == "https" and urllib.parse.urlsplit(newurl).scheme.lower() == "http":
            raise urllib.error.URLError(fnbf_netguard.Refused("redirect refused: downgrade from https to http"))
        why = url_problem(newurl)  # the address itself is checked when the next hop connects
        if why:
            raise urllib.error.URLError(fnbf_netguard.Refused(f"redirect refused: {why}"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _gunzip(body: bytes, encoding: str, max_bytes: int) -> tuple[bytes, bool]:
    if encoding.lower() not in ("gzip", "x-gzip", "deflate"):
        return body, False
    wbits = 16 + zlib.MAX_WBITS if "gzip" in encoding.lower() else zlib.MAX_WBITS
    try:
        out = zlib.decompressobj(wbits).decompress(body, max_bytes + 1)
    except zlib.error:
        raise FetchError("undecodable compressed body") from None
    return out[:max_bytes], len(out) > max_bytes


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Follows nothing: a 3xx answer comes back as it is (urllib raises it as an HTTPError, which default_get returns)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def default_get(url: str, timeout: int = TIMEOUT, max_bytes: int = MAX_BYTES, follow_redirects: bool = True) -> RawResponse:
    """One public GET. No cookies are kept, no proxy is used, every connection (and so every redirect hop) goes
    through the address guard. A guard refusal raises Refusal. With follow_redirects=False a 3xx answer is returned as it is."""
    why = url_problem(url)
    if why:
        raise Refusal(why)
    opener = fnbf_netguard.build_opener(_SafeRedirect() if follow_redirects else _NoRedirect())
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.4",
        "Accept-Language": "en;q=0.8,pl;q=0.8,*;q=0.4", "Accept-Encoding": "gzip"})
    try:
        r = opener.open(req, timeout=timeout)
        status = getattr(r, "status", 200)
    except urllib.error.HTTPError as e:   # 4xx and 5xx still carry a body worth classifying
        r, status = e, e.code
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
        refused = fnbf_netguard.refusal_of(e)
        if refused is not None:
            raise Refusal(str(refused)[:200]) from None
        raise FetchError(f"{type(e).__name__}: {str(e)[:120]}") from None
    try:
        raw = r.read(max_bytes + 1)
        headers = {k.lower(): v for k, v in r.headers.items()}
        final = r.geturl() if hasattr(r, "geturl") else url
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise FetchError(f"{type(e).__name__}: {str(e)[:120]}") from None
    finally:
        try:
            r.close()
        except Exception:
            pass
    body, trunc = raw[:max_bytes], len(raw) > max_bytes
    body, trunc2 = _gunzip(body, headers.get("content-encoding", ""), max_bytes)
    return RawResponse(status, headers, body, final, trunc or trunc2)


# --------------------------------------------------------------------------- decoding and block detection


def decode_body(body: bytes, content_type: str = "") -> str:
    m = re.search(r"charset=([\w.-]+)", content_type or "", re.I)
    enc = m.group(1) if m else None
    if not enc:
        head = body[:4096].decode("ascii", "ignore")
        m = re.search(r"<meta[^>]+charset=[\"']?([\w.-]+)", head, re.I) or \
            re.search(r"<meta[^>]+content=[\"'][^\"']*charset=([\w.-]+)", head, re.I)
        enc = m.group(1) if m else None
    for cand in ([enc] if enc else []) + ["utf-8"]:
        try:
            return body.decode(cand)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace")


def detect_block(http_status: int, request_url: str, final_url: str, html: str, text_len: int,
                 jsonld_free: bool | None) -> dict | None:
    """{'kind', 'reason', 'blocking'} or None. Heuristics: a false alarm costs a pasted text, a miss costs a wrong report."""
    low = html[:300000].lower()
    if http_status == 401:
        return {"kind": "LOGIN", "reason": "HTTP 401: the page asks for authentication", "blocking": True}
    if http_status == 402:
        return {"kind": "PAYWALL", "reason": "HTTP 402: payment required", "blocking": True}
    if http_status in (403, 429, 451):
        why = {403: "HTTP 403: access denied (bot check or login)", 429: "HTTP 429: rate limited",
               451: "HTTP 451: unavailable for legal reasons"}[http_status]
        return {"kind": "ACCESS_DENIED", "reason": why, "blocking": True}
    if text_len < SHORT_TEXT:
        if any(m in low for m in CAPTCHA_MARKERS):
            return {"kind": "CAPTCHA", "reason": "the page presents a CAPTCHA", "blocking": True}
        if any(m in low[:60000] for m in BOT_MARKERS):
            return {"kind": "BOT_CHECK", "reason": "the page presents a bot check", "blocking": True}
        a, b = urllib.parse.urlsplit(request_url), urllib.parse.urlsplit(final_url or request_url)
        if a.path.rstrip("/") != b.path.rstrip("/") and LOGIN_PATH.search(b.path + ("?" + b.query if b.query else "")):
            return {"kind": "LOGIN", "reason": "redirected to a login page", "blocking": True}
        if 'type="password"' in low.replace("'", '"') or any(m in low for m in LOGIN_TEXT):
            return {"kind": "LOGIN", "reason": "the page asks the visitor to sign in", "blocking": True}
    if any(m in low for m in PAYWALL_TEXT) or jsonld_free is False:
        if text_len < SHORT_TEXT:
            return {"kind": "PAYWALL", "reason": "the article is behind a paywall (only a teaser is public)", "blocking": True}
        return {"kind": "PARTIAL_PAYWALL", "reason": "paywall markers present; only the public part was read", "blocking": False}
    return None


# --------------------------------------------------------------------------- robots.txt


def robots_url(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    return f"{p.scheme}://{p.netloc}/robots.txt"


def _takes(fn: Callable, name: str) -> bool:
    try:
        return name in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def robots_check(url: str, http_get: Callable = default_get, timeout: int = TIMEOUT) -> tuple[bool, str]:
    """(allowed, note). 2xx: the rules apply. 4xx: no rules (allowed, RFC 9309 §2.3.1.3). 5xx, another
    non-2xx/4xx status, or a network error: assumed disallowed (RFC 9309 §2.3.1.4); never read as allowed.
    robots.txt is never read through a redirect: a 3xx answer (also to the same host with another scheme, or to a www. variant)
    is "could not be checked", and so is an answer that came from another address than the one asked (a fetcher that followed a
    redirect itself). A refusal by the address guard is NOT a network error: it raises Refusal and the caller refuses the whole fetch."""
    robots = robots_url(url)
    try:
        r = http_get(robots, timeout, ROBOTS_MAX, **({"follow_redirects": False} if _takes(http_get, "follow_redirects") else {}))
    except Refusal:
        raise
    except FetchError as e:
        return False, f"robots.txt not reachable ({str(e)[:80]}), so it {UNCHECKED_MARK}; assumed disallowed"
    if 300 <= r.status < 400:
        return False, f"robots.txt answered with a redirect (HTTP {r.status}), which is not followed, so it {UNCHECKED_MARK}; assumed disallowed"
    if r.url and not fnbf_netguard.same_address(r.url, robots):
        return False, f"robots.txt was answered from another address ({urllib.parse.urlsplit(r.url).netloc[:80]}), so it {UNCHECKED_MARK}; assumed disallowed"
    if 200 <= r.status < 300 and (r.truncated or len(r.body) > ROBOTS_MAX):
        return False, f"robots.txt is longer than the {ROBOTS_MAX} byte read limit, so its rules are not guessed and it {UNCHECKED_MARK}; assumed disallowed"
    if 200 <= r.status < 300:
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(decode_body(r.body, r.headers.get("content-type", "")).splitlines())
        if rp.can_fetch(ROBOTS_AGENT, url):
            return True, ""
        return False, "robots.txt disallows this path for FNBF"
    if 400 <= r.status < 500:
        return True, ""
    return False, f"robots.txt answered HTTP {r.status}, so it {UNCHECKED_MARK}; assumed disallowed"


def robots_status(note: str) -> str:
    """The status of a robots.txt refusal: the site said no (ROBOTS), or it could not be read (ROBOTS_UNCHECKED)."""
    return ROBOTS_UNCHECKED if UNCHECKED_MARK in (note or "") else ROBOTS


# --------------------------------------------------------------------------- archive (read-only fallback)


def snapshot_raw_url(snapshot_url: str) -> str | None:
    """Wayback snapshot URL -> the raw capture (id_), https, host-checked. None if it is not a Wayback URL."""
    p = urllib.parse.urlsplit(snapshot_url)
    if (p.hostname or "").lower() not in ("web.archive.org", "archive.org"):
        return None
    m = re.match(r"^/web/(\d{4,14})(?:[a-z]{2}_)?/(.+)$", p.path + (("?" + p.query) if p.query else ""))
    if not m:
        return None
    return f"https://web.archive.org/web/{m.group(1)}id_/{m.group(2)}"


def wayback_lookup(url: str, http_get: Callable = default_get, timeout: int = TIMEOUT) -> dict | None:
    """Wayback availability API. {'timestamp', 'snapshot_url'} or None. A read-only metadata lookup."""
    api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="")
    try:
        r = http_get(api, timeout, 200_000)
        closest = json.loads(r.body.decode("utf-8", "replace")).get("archived_snapshots", {}).get("closest") or {}
    except (FetchError, ValueError, AttributeError):
        return None
    if not closest.get("available") or not str(closest.get("status", "200")).startswith("2"):
        return None
    raw = snapshot_raw_url(closest.get("url", ""))
    return {"timestamp": closest.get("timestamp", ""), "snapshot_url": raw} if raw else None


# --------------------------------------------------------------------------- main entry


def _classify(res: RawResponse, url: str, out: FetchResult) -> FetchResult:
    out.final_url, out.http_status = res.url, res.status
    out.content_type = (res.headers.get("content-type") or "").split(";")[0].strip().lower()
    if res.truncated:
        out.notes.append(f"response cut at {MAX_BYTES} bytes")
    ct = out.content_type
    if res.status not in (401, 402, 403, 429, 451) and ct and not (ct.startswith("text/") or "html" in ct or "xml" in ct):
        out.status = NOT_TEXT
        out.error = f"content type {ct} is not text (Phase 1 reads HTML and plain text; paste the text for PDFs and media)"
        return out
    out.html = decode_body(res.body, res.headers.get("content-type", ""))
    out.page = fnbf_extract.extract(out.html, res.url)
    block = detect_block(res.status, url, res.url, out.html, out.page["chars"], out.page.get("free_to_read"))
    if block and block["blocking"]:
        out.status, out.block = BLOCKED, {"kind": block["kind"], "reason": block["reason"]}
        return out
    if block:
        out.notes.append(block["reason"])
    if res.status >= 400:
        out.status, out.error = UNREACHABLE, f"HTTP {res.status}"
        return out
    if out.page["chars"] < NO_TEXT_BELOW:
        out.status = NO_TEXT
        out.error = "almost no readable text (the page may be rendered by scripts); paste the text instead"
        return out
    out.status = OK
    return out


def fetch_page(url: str, *, http_get: Callable = default_get, archive: bool = False, timeout: int = TIMEOUT,
               max_bytes: int = MAX_BYTES, ignore_robots: bool = False) -> FetchResult:
    url = (url or "").strip()
    out = FetchResult(status=UNREACHABLE, url=url)
    why = url_problem(url)
    if why:
        out.status, out.error = REFUSED, why
        return out
    if ignore_robots:
        out.notes.append("robots.txt was not consulted (--ignore-robots, opt-in)")
    else:
        try:
            allowed, note = robots_check(url, http_get, timeout)
        except Refusal as e:
            out.status, out.error = REFUSED, f"address guard: {e}"
            return out  # a refused destination is refused for the page too: nothing is fetched, nothing is archived
        if note:
            out.notes.append(note)
        if not allowed:
            out.status, out.error = robots_status(note), note
            return out  # no page fetch and no archive copy
    try:
        res = http_get(url, timeout, max_bytes)
    except Refusal as e:
        out.status, out.error = REFUSED, f"address guard: {e}"
        return out
    except FetchError as e:
        out.error = str(e)
    else:
        out = _classify(res, url, out)
        if out.status != UNREACHABLE:
            return out
    # Only a page that is gone or down may fall back to a read-only archive capture, and only on request.
    if archive and out.status == UNREACHABLE:
        snap = wayback_lookup(url, http_get, timeout)
        if snap:
            try:
                res = http_get(snap["snapshot_url"], timeout, max_bytes)
            except FetchError as e:
                out.notes.append(f"archive snapshot unreachable: {e}")
                return out
            got = _classify(res, snap["snapshot_url"], FetchResult(status=UNREACHABLE, url=url))
            if got.status == OK:
                got.source, got.archive = "archive", snap
                got.url, got.final_url = url, snap["snapshot_url"]
                got.notes.append(f"the live page was unreachable ({out.error}); text is from a public web-archive capture of {snap['timestamp']}")
                return got
            out.notes.append(f"archive capture not usable ({got.status})")
        else:
            out.notes.append("no archive capture found")
    return out
