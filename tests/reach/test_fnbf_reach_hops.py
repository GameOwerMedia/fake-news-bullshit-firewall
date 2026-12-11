"""Offline tests of the readers with a fetcher that can be told not to follow redirects: every hop of a page is walked here and
checked (address rules, https to http, the robots.txt of its own scheme and host) before it is requested; one deadline for the
page; a reading proxy with a deadline of its own; block pages by what the page shows; a name that does not exist and an archive."""
from __future__ import annotations

import io
import socket
import urllib.parse

import pytest

import fnbf_netguard
import fnbf_reach as cr
from reach_helpers import Clock, FakeNet, Resp, fx_bytes, now

PAGE = "https://news.example.com/harbour"
ROBOTS = "https://news.example.com/robots.txt"
OTHER = "https://other.example.org"
FEED = "https://news.example.com/feed.xml"
REDIRECTS = (301, 302, 303, 307, 308)


class HopNet(FakeNet):
    """A fetcher that takes follow_redirects and deadline, as the reference fetcher does. With follow_redirects=False it answers
    a redirect as it is; otherwise it follows it itself (as the reference fetcher does by default)."""

    def __init__(self):
        super().__init__()
        self.deadlines: list = []

    def __call__(self, url, method="GET", headers=None, follow_redirects=None, deadline=None):
        self.deadlines.append((url, deadline))
        resp = FakeNet.__call__(self, url, method, headers)
        loc = resp.headers.get("location") if isinstance(resp, Resp) else None
        if follow_redirects is not False and loc and resp.status in REDIRECTS:
            return self(urllib.parse.urljoin(url, loc), method, headers, follow_redirects, deadline)
        return resp


def mk(net, **kw):
    clk = Clock()
    kw.setdefault("env", {})
    return cr.Reach(net, now=now, clock=clk, sleep=clk.sleep, **kw), clk


def article(net, url=PAGE):
    return net.add(url, 200, fx_bytes("web_article.html"), {"content-type": "text/html"})


def moved(net, url, to, status=302):
    return net.add(url, status, "", {"location": to})


# ------------------------------------------------------------------------------------------------ hops of a page

def test_a_hop_that_robots_txt_disallows_is_never_requested():
    net = HopNet().add(ROBOTS, 200, "User-agent: *\nDisallow: /secret\n")
    moved(net, PAGE, "/secret")
    article(net, "https://news.example.com/secret")
    res = mk(net)[0].web(PAGE)
    assert res["status"] == "DISALLOWED_BY_ROBOTS" and res["content"] == []
    assert "https://news.example.com/secret" not in net.urls() and net.urls() == [ROBOTS, PAGE]


def test_a_hop_on_another_host_is_asked_of_its_own_robots_txt_first_and_never_requested_when_that_cannot_be_read():
    net = HopNet().add(ROBOTS, 404, "").add(f"{OTHER}/robots.txt", 503, "busy")
    moved(net, PAGE, f"{OTHER}/story")
    article(net, f"{OTHER}/story")
    res = mk(net)[0].web(PAGE)
    assert res["status"] == "ROBOTS_UNCHECKED" and f"{OTHER}/story" not in net.urls()
    net = HopNet().add(ROBOTS, 404, "").add(f"{OTHER}/robots.txt", 404, "")
    moved(net, PAGE, f"{OTHER}/story")
    article(net, f"{OTHER}/story")
    res = mk(net)[0].web(PAGE)
    assert res["status"] == "OK" and net.urls() == [ROBOTS, PAGE, f"{OTHER}/robots.txt", f"{OTHER}/story"]


def test_the_fetcher_is_told_not_to_follow_redirects_and_every_request_gets_the_time_that_is_left():
    net = HopNet().add(ROBOTS, 404, "")
    moved(net, PAGE, "/harbour2")
    article(net, "https://news.example.com/harbour2")
    res = mk(net)[0].web(PAGE)
    assert res["status"] == "OK"
    assert [u for u, _d in net.deadlines] == [ROBOTS, PAGE, "https://news.example.com/harbour2"]
    assert all(d is not None and 0 < d <= cr.PAGE_DEADLINE for _u, d in net.deadlines)


def test_a_downgrade_from_https_to_http_is_refused_before_it_is_requested_whatever_the_case_of_the_scheme():
    for target in ("http://news.example.com/x", "HTTP://news.example.com/x", "Http://news.example.com/x"):
        net = HopNet().add(ROBOTS, 404, "")
        moved(net, PAGE, target)
        article(net, "http://news.example.com/x")
        res = mk(net)[0].web(PAGE)
        assert res["status"] == "REFUSED_BY_GUARD" and "http://news.example.com/x" not in net.urls(), target
    net = HopNet().add(ROBOTS, 404, "")                      # a chain that stays on https through an upper-case scheme and then steps down
    moved(net, PAGE, "HTTPS://news.example.com/b")
    moved(net, "https://news.example.com/b", "http://news.example.com/c")
    res = mk(net)[0].web(PAGE)
    assert res["status"] == "REFUSED_BY_GUARD" and "http://news.example.com/c" not in net.urls()


@pytest.mark.parametrize("target", ["ftp://news.example.com/x", "file:///etc/passwd", "https://user:pw@news.example.com/x", "javascript:alert(1)",
                                    "https://exa..mple.com/x"])
def test_a_redirect_to_a_bad_address_is_bad_input_and_exit_two(target):
    net = HopNet().add(ROBOTS, 404, "")
    moved(net, PAGE, target)
    res = mk(net)[0].web(PAGE)
    assert res["status"] == "BAD_INPUT" and len(net.urls()) == 2
    out, err, clk = io.StringIO(), io.StringIO(), Clock()
    code = cr.main(["web", PAGE], http_get=net, env={}, stdout=out, stderr=err, now=now, clock=clk, sleep=clk.sleep)
    assert code == 2


def test_a_feed_hop_to_a_disallowed_path_is_never_requested_and_a_feed_does_not_leave_its_host():
    net = HopNet().add(ROBOTS, 200, "User-agent: *\nDisallow: /private\n")
    moved(net, FEED, "/private/feed.xml")
    net.add("https://news.example.com/private/feed.xml", 200, fx_bytes("feed_rss.xml"), {"content-type": "application/xml"})
    res = mk(net)[0].feed(FEED)
    assert res["status"] == "DISALLOWED_BY_ROBOTS" and "https://news.example.com/private/feed.xml" not in net.urls()
    net = HopNet().add(ROBOTS, 404, "")
    moved(net, FEED, f"{OTHER}/feed.xml")
    net.add(f"{OTHER}/feed.xml", 200, fx_bytes("feed_rss.xml"), {"content-type": "application/xml"})
    res = mk(net)[0].feed(FEED)
    assert res["status"] == "UPSTREAM_BROKEN" and f"{OTHER}/feed.xml" not in net.urls()


def test_a_robots_txt_cut_at_the_read_limit_is_not_read_as_rules():
    body = "User-agent: *\n" + "# padding\n" * 52000 + "Disallow: /secret\n" + "# more\n" * 10
    assert len(body) > cr.ROBOTS_MAX
    net = HopNet().add(ROBOTS, 200, body)
    article(net)
    res = mk(net)[0].web(PAGE)
    assert res["status"] == "ROBOTS_UNCHECKED" and net.urls() == [ROBOTS]
    assert "not guessed" in res["error"]["message"]
    net = HopNet().add(ROBOTS, 200, body[:cr.ROBOTS_MAX - 100] + "\n")           # a file that fits is read as before
    article(net)
    assert mk(net)[0].web(PAGE)["status"] == "OK"


WWW_ROBOTS = "https://www.news.example.com/robots.txt"
ROBOTS_TARGETS = [WWW_ROBOTS, "http://news.example.com/robots.txt", ROBOTS + "?again", "https://news.example.com/other/robots.txt"]


@pytest.mark.parametrize("status", REDIRECTS)
@pytest.mark.parametrize("target", ROBOTS_TARGETS)
def test_robots_txt_is_asked_without_following_and_any_redirect_for_it_means_it_could_not_be_checked(status, target):
    for rules in ("User-agent: *\nAllow: /\n", ""):                 # the target would have allowed the page, or would have said nothing
        net = HopNet()
        moved(net, ROBOTS, target, status)
        net.add(target, 200 if rules else 404, rules)
        article(net)
        res = mk(net)[0].web(PAGE)
        assert res["status"] == "ROBOTS_UNCHECKED" and net.urls() == [ROBOTS], (status, target)
        assert [(a["backend"], a["http_status"]) for a in res["attempts"]] == [("robots", status)]


@pytest.mark.parametrize("final", ROBOTS_TARGETS)
def test_a_fetcher_that_follows_redirects_itself_gives_no_robots_answer_when_it_came_from_another_address(final):
    for status, body in ((200, "User-agent: *\nAllow: /\n"), (404, "")):
        net = FakeNet().add(ROBOTS, status, body, final_url=final)
        article(net)
        res = mk(net)[0].web(PAGE)
        assert res["status"] == "ROBOTS_UNCHECKED" and PAGE not in net.urls(), (final, status)
    net = FakeNet().add(ROBOTS, 404, "", final_url="HTTPS://News.Example.com/robots.txt")      # the same address in other letters is the same address
    article(net)
    assert mk(net)[0].web(PAGE)["status"] == "OK"


def test_a_feed_reads_robots_txt_the_same_way():
    net = HopNet()
    moved(net, ROBOTS, WWW_ROBOTS, 301)
    net.add(WWW_ROBOTS, 404, "")
    net.add(FEED, 200, fx_bytes("feed_rss.xml"), {"content-type": "application/xml"})
    res = mk(net)[0].feed(FEED)
    assert res["status"] == "ROBOTS_UNCHECKED" and net.urls() == [ROBOTS]


def test_the_robots_read_and_the_hops_of_one_page_share_one_deadline():
    holder = {}

    def slow_robots(url, method, headers):
        holder["clk"].advance(cr.PAGE_DEADLINE + 1)
        return Resp(404, "", {}, url)
    net = HopNet().add(ROBOTS, 404, "")
    net.routes[ROBOTS] = slow_robots
    article(net)
    r, clk = mk(net)
    holder["clk"] = clk
    res = r.web(PAGE)
    assert res["status"] == "TIMEOUT" and PAGE not in net.urls()


def test_the_reading_proxy_has_a_deadline_of_its_own():
    holder = {}

    def shell(url, method, headers):
        holder["clk"].advance(cr.PAGE_DEADLINE - 1)               # the direct fetch used up nearly all of its time
        return Resp(200, fx_bytes("web_shell.html"), {"content-type": "text/html"}, url)
    jina = "https://r.jina.ai/" + PAGE
    net = HopNet().add(ROBOTS, 404, "").add(jina, 200, "Title: Harbour\nMarkdown Content:\n" + "Readable text from the proxy about the harbour budget. " * 5)
    net.routes[PAGE] = shell
    r, clk = mk(net, allow_third_party=("jina",))
    holder["clk"] = clk
    res = r.web(PAGE, third_party="jina")
    assert res["status"] == "OK" and res["backend"] == "third-party:jina", res["error"]
    left = dict(net.deadlines)[jina]
    assert left > cr.PAGE_DEADLINE - 5


# ------------------------------------------------------------------------------------------------ pages that are blocks by what they show

def short_page(extra="", title="Example", body="<p>Welcome to the site, nothing else to see here at all.</p>"):
    return f"<html><head><title>{title}</title>{extra}</head><body>{body}</body></html>"


def web_of(body, status=200, **kw):
    net = HopNet().add(ROBOTS, 404, "").add(PAGE, status, body, {"content-type": "text/html"})
    return mk(net, **kw)[0].web(PAGE), net


def test_text_inside_noscript_counts_as_visible_text_for_the_bot_check_phrases():
    res, _ = web_of(short_page(body="<noscript>Please verify you are human to continue.</noscript><p>Visible text of about a hundred characters, no more.</p>"))
    assert res["status"] == "PLATFORM_BLOCKED"


def test_a_bot_wall_that_says_so_only_inside_noscript_is_not_sent_to_the_reading_proxy():
    body = short_page(body="<noscript>verify you are human</noscript>")                 # under forty characters of visible text
    net = HopNet().add(ROBOTS, 404, "").add(PAGE, 200, body, {"content-type": "text/html"}).add("https://r.jina.ai/" + PAGE, 200, "Markdown Content:\n" + "text " * 40)
    res = mk(net, allow_third_party=("jina",))[0].web(PAGE, third_party="jina")
    assert res["status"] == "PLATFORM_BLOCKED" and "https://r.jina.ai/" + PAGE not in net.urls()


def test_a_script_file_name_is_not_a_bot_check_and_a_not_found_page_stays_not_found():
    script = '<script src="/js/captcha-loader.js"></script>'
    long_text = "<p>" + "A sentence of the page that is long enough to make the text more than fifteen hundred characters. " * 25 + "</p>"
    res, _ = web_of(short_page(extra=script, body=long_text))
    assert res["status"] == "OK"
    res, _ = web_of(short_page(extra=script, body="<p>Not found.</p>"), status=404)
    assert res["status"] == "NOT_FOUND"
    res, _ = web_of(short_page(body="<p>This page is not found. Our captcha and access denied pages are elsewhere.</p>"), status=404)
    assert res["status"] == "NOT_FOUND"
    res, _ = web_of(short_page(extra=script, body="<p>Please solve the captcha.</p>"), status=403)
    assert res["status"] == "PLATFORM_BLOCKED"
    res, _ = web_of(short_page(extra=script, title="Just a moment...", body="<p>Checking</p>"), status=404)
    assert res["status"] == "PLATFORM_BLOCKED"            # a strong phrase in what the visitor sees still counts


def test_a_title_that_is_a_bot_check_counts_wherever_it_sits_in_the_document():
    long_text = "<p>" + "A sentence of the page that is long enough to make the text more than fifteen hundred characters. " * 25 + "</p>"
    res, _ = web_of("<html><body><title>Access Denied</title>" + long_text + "</body></html>")
    assert res["status"] == "PLATFORM_BLOCKED"
    res, _ = web_of("<html><body>" + long_text + "<title>Captcha | Example News</title></body></html>")
    assert res["status"] == "PLATFORM_BLOCKED"
    res, _ = web_of("<html><body><title>Access Denied: how the courts decide press cases</title>" + long_text + "</body></html>")
    assert res["status"] == "OK"


def test_an_unclosed_title_is_cut_and_does_not_swallow_the_text_of_the_page():
    wall = "<p>Checking your browser before accessing the site. This takes a few seconds.</p>"
    html = "<html><head><title>Home" + " x" * 150 + "<body>" + wall
    page = cr.html_to_text(html)
    assert len(page["title"]) <= cr.UNCLOSED_TITLE_MAX and "checking your browser" in page["text"].lower()
    closed = cr.html_to_text("<html><head><title>Plain title</title></head><body><p>Body text.</p></body></html>")
    assert (closed["title"], closed["text"]) == ("Plain title", "Body text.")
    assert cr.html_to_text("<title>" + "t" * 1000 + "</title><p>Body.</p>")["title"] == "t" * 300           # a closed title is as before
    two = cr.html_to_text("<html><head><title>One" + " x" * 150 + "<title>Two" + " y" * 150 + "<body><p>Checking your browser before accessing the site.</p>")
    assert "checking your browser" in two["text"].lower() and len(two["title"]) <= 2 * cr.UNCLOSED_TITLE_MAX      # a second unclosed title is cut too
    many = cr.html_to_text("<title>t " * 60 + "<p>Text after many titles.</p>")
    assert isinstance(many["text"], str)                                                                      # beyond the limit the rest stays in the last title: no crash, no loop
    big = "<title" * 40000                                        # no closing angle bracket anywhere: no quadratic scan
    cr.html_to_text(big, budget=5.0)


LONG_TAIL = "y" * 1500
CLEAN_BODY = "<p>" + "A sentence of the page that is long enough to make the text more than fifteen hundred characters. " * 25 + "</p>"


def test_the_cut_of_an_unclosed_title_never_hides_a_bot_check_phrase():
    for html in ("<title>" + "x" * 200 + "access denied" + LONG_TAIL,                  # the phrase right after the cut, a long tail behind it
                 "<title>" + "x" * 195 + "access denied" + LONG_TAIL,                  # the phrase straddles the cut
                 "<title>" + "x" * 801 + "just a moment" + LONG_TAIL,                   # a strong phrase far beyond the head of the page
                 "<title>Home" + "<p>" + "x " * 100 + "</p>" + "<p>Please solve the captcha.</p>" + CLEAN_BODY):
        res, _ = web_of(html)
        assert res["status"] == "PLATFORM_BLOCKED", html[:60]


def test_the_cut_of_an_unclosed_title_never_hides_a_sign_in_wall():
    walls = ("<title>Home" + " x" * 120 + "<p>Please sign in to continue.</p>" + CLEAN_BODY,
             "<title>Home" + " x" * 120 + '<form><input type="password" name="p"></form>' + CLEAN_BODY,
             "<title>" + "x" * 190 + '<input type="password">' + CLEAN_BODY)             # the cut would fall inside the tag
    for html in walls:
        res, _ = web_of(html)
        assert res["status"] == "LOGIN_REQUIRED", html[:60]


def test_an_unclosed_title_does_not_hide_a_phrase_after_the_limit_of_cuts_either():
    html = "<title>" + "x" * 210 + "\n" * 1
    html = html * (cr.MAX_UNCLOSED_TITLES + 1) + "<title>just a moment" + " z" * 60
    res, _ = web_of(html)
    assert res["status"] == "PLATFORM_BLOCKED"


def test_a_page_with_an_unclosed_title_and_nothing_to_hide_is_still_read():
    res, _ = web_of("<html><head><title>Home" + " x" * 150 + "<body>" + CLEAN_BODY)
    assert res["status"] == "OK"
    page = cr.html_to_text("<title>Home" + " x" * 150 + "<p>Body one.</p><title>Two" + " y" * 150 + "<p>Body two.</p>")
    assert page["title_cut"] and "Body one." in page["flow"] and "Body two." in page["flow"] and "x x" in page["flow"]
    closed = cr.html_to_text("<title>Plain</title><p>Body.</p>")
    assert closed["title_cut"] is False and closed["flow"] == ""


def test_a_not_found_page_with_an_unclosed_title_is_a_bot_check_only_when_what_a_visitor_reads_says_so():
    wall = "<p>Checking your browser before accessing the site. This takes a few seconds.</p>"
    res, _ = web_of("<html><head><title>Not found" + " x" * 150 + "<body>" + wall, status=404)
    assert res["status"] == "PLATFORM_BLOCKED"
    res, _ = web_of("<html><head><title>Not found" + " x" * 150 + "<body><p>This page is gone.</p>", status=404)
    assert res["status"] == "NOT_FOUND"
    res, _ = web_of("<html><head><title>Just a moment...<body><p>This page is gone.</p>", status=404)
    assert res["status"] == "PLATFORM_BLOCKED"                    # the title itself holds the strong phrase


# ------------------------------------------------------------------------------------------------ names that cannot be encoded, names that do not exist

@pytest.mark.parametrize("url", ["https://exa..mple.com/x", "https://" + "a" * 70 + ".example.com/x", "https://bad" + chr(0xFFFD) + ".example.com/x",
                                 "https://.example.com/x"])
def test_a_host_name_that_cannot_be_encoded_is_bad_input_everywhere(url):
    net = HopNet()
    r, _ = mk(net)
    for call in (lambda: r.web(url), lambda: r.feed(url), lambda: r.archive_availability(url), lambda: r.archive_snapshot(url)):
        res = call()
        assert res["status"] == "BAD_INPUT", (url, res["status"])
    assert net.calls == []


def _lookup_fails(monkeypatch, number):
    def lookup(host, port, *a, **k):
        raise socket.gaierror(number, "lookup failed")
    monkeypatch.setattr(fnbf_netguard, "_getaddrinfo", lookup)


AVAIL_DEAD = "https://archive.org/wayback/available?url=https%3A%2F%2Fexpired.example.com%2Fstory"


def test_a_name_that_does_not_exist_is_still_asked_of_the_archive_and_never_fetched(monkeypatch):
    _lookup_fails(monkeypatch, socket.EAI_NONAME)
    net = HopNet().add(AVAIL_DEAD, 200, fx_bytes("archive_empty.json"))
    res = mk(net)[0].archive_availability("https://expired.example.com/story")
    assert res["status"] == "OK" and net.urls() == [AVAIL_DEAD]
    net = HopNet().add(AVAIL_DEAD, 200, fx_bytes("archive_empty.json"))
    res = mk(net)[0].archive_snapshot("https://expired.example.com/story")
    assert AVAIL_DEAD in net.urls() and res["status"] != "REFUSED_BY_GUARD"
    assert "https://expired.example.com/story" not in net.urls()


@pytest.mark.parametrize("number", [socket.EAI_AGAIN, socket.EAI_FAIL, 12345])
def test_a_lookup_that_could_not_be_completed_is_not_handed_to_the_archive(monkeypatch, number):
    _lookup_fails(monkeypatch, number)
    net = HopNet().add(AVAIL_DEAD, 200, fx_bytes("archive_empty.json"))
    r, _ = mk(net)
    assert r.archive_availability("https://expired.example.com/story")["status"] == "REFUSED_BY_GUARD"
    assert r.archive_snapshot("https://expired.example.com/story")["status"] == "REFUSED_BY_GUARD" and net.calls == []


def test_an_empty_answer_or_a_private_address_is_not_handed_to_the_archive(monkeypatch):
    for answer in ([], [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.8", 443))]):
        monkeypatch.setattr(fnbf_netguard, "_getaddrinfo", lambda host, port, *a, _a=answer, **k: _a)
        net = HopNet()
        assert mk(net)[0].archive_availability("https://expired.example.com/story")["status"] == "REFUSED_BY_GUARD" and net.calls == []


def test_the_reading_proxy_is_never_given_a_name_that_does_not_exist(monkeypatch):
    _lookup_fails(monkeypatch, socket.EAI_NONAME)
    jina = "https://r.jina.ai/" + PAGE
    net = HopNet().add(ROBOTS, 404, "").add(PAGE, 200, fx_bytes("web_shell.html"), {"content-type": "text/html"}).add(jina, 200, "Markdown Content:\n" + "text " * 40)
    res = mk(net, allow_third_party=("jina",))[0].web(PAGE, third_party="jina")
    assert jina not in net.urls() and res["status"] in ("REFUSED_BY_GUARD", "UNREADABLE")
