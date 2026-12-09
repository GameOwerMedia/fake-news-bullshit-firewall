"""Offline HTML fixtures and a fake network for the Phase 1 tests. Everything is fictional (example domains)."""
import gzip
import json

import helpers  # noqa: F401  (sys.path)
from fnbf_fetch import FetchError, RawResponse

JSONLD = json.dumps({"@context": "https://schema.org", "@type": "NewsArticle", "headline": "Council votes on bridge budget",
                     "datePublished": "2026-03-04T09:30:00+01:00", "author": {"@type": "Person", "name": "Jane Roe"},
                     "publisher": {"@type": "Organization", "name": "Example Daily"}})

BODY = [
    'Mayor John Doe said "we will not close any school this year" during the council meeting on 3 March 2026.',
    "The council approved 4.2 million for the new bridge, up 300% from last year, according to the budget office.",
    "I think this is the best decision the council has taken in a decade.",
    "A photo shared online shows the flooded main street, but it was first published in 2019.",
    "The bridge will open to traffic by 2028 if the schedule holds.",
]


def article_html(extra_head="", extra_body="", paragraphs=None, lang="en", with_ld=True):
    paras = "".join(f"<p>{p}</p>" for p in (paragraphs or BODY))
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><title>Council votes on bridge budget | Example Daily</title>
<meta property="og:title" content="Council votes on bridge budget | Example Daily"><meta property="og:site_name" content="Example Daily">
<meta name="author" content="Jane Roe"><meta property="article:published_time" content="2026-03-04T09:30:00+01:00">
<link rel="canonical" href="https://news.example.com/council-bridge">
{('<script type="application/ld+json">' + JSONLD + '</script>') if with_ld else ''}{extra_head}</head>
<body><nav><a href="/">Home</a> <a href="/world">World</a> <a href="/sport">Sport</a></nav>
<div class="cookie-banner"><p>We use cookies to improve your experience on this site, accept them all.</p></div>
<aside class="sidebar related-stories"><h3>Related stories</h3><ul><li><a href="/a">Another story about something else entirely</a></li></ul></aside>
<article><h1>Council votes on bridge budget</h1><p class="byline">By Jane Roe</p>{paras}</article>{extra_body}
<footer><p>Copyright Example Daily. All rights reserved.</p></footer></body></html>"""


def long_paragraphs(n=40):
    return [f"Sentence number {i} says the council spent {i} thousand on the bridge in 2026, the budget office reported." for i in range(n)]


def resp(status=200, body="", ctype="text/html; charset=utf-8", url="https://news.example.com/a", headers=None):
    h = {"content-type": ctype}
    h.update(headers or {})
    data = body if isinstance(body, bytes) else body.encode("utf-8")
    return RawResponse(status, h, data, url)


class FakeNet:
    """http_get replacement: routes by exact URL; records every request."""

    def __init__(self, routes=None, default=None):
        self.routes, self.default, self.calls = routes or {}, default, []

    def __call__(self, url, timeout=25, max_bytes=3_000_000):
        if url.endswith("/robots.txt") and url not in self.routes:
            self.robots_calls = getattr(self, "robots_calls", []) + [url]
            return RawResponse(404, {"content-type": "text/plain"}, b"", url)
        self.calls.append(url)
        r = self.routes.get(url, self.default)
        if r is None:
            raise FetchError("no route in the fake network: " + url)
        if isinstance(r, Exception):
            raise r
        return r

    def hosts(self):
        from urllib.parse import urlsplit
        return {urlsplit(c).hostname for c in self.calls}


def gz(text: str) -> bytes:
    return gzip.compress(text.encode("utf-8"))
