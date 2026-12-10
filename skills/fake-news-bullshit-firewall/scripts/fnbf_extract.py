"""fnbf_extract - readability-style text and metadata extraction from HTML. Stdlib only.

extract(html, base_url) -> dict with title, author, published, modified, site, canonical, language,
description, text, paragraphs, chars, free_to_read, signals. The approach is the familiar one: drop
scripts, forms, navigation and elements whose class or id looks like boilerplate; score containers by
the paragraphs inside them, penalised by link density; keep the block text of the best container.
It is a heuristic: the report keeps the extracted text next to the claims so a reader can see what was read.

The page is untrusted data. Nothing here executes or follows anything in it.
"""
from __future__ import annotations

import html as _html
import json
import re
import urllib.parse
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
DROP = {"script", "style", "noscript", "template", "svg", "iframe", "canvas", "form", "button", "select", "option",
        "textarea", "object", "head", "dialog"}
BOILER_TAGS = {"nav", "header", "footer", "aside", "menu"}
BLOCKS = {"p", "h2", "h3", "h4", "li", "blockquote", "figcaption", "pre"}
UNLIKELY = re.compile(r"comment|sidebar|related|promo|advert|(^|[-_ ])ads?([-_ ]|$)|banner|cookie|consent|newsletter|subscribe|"
                      r"share|social|footer|menu|nav(bar|igation)?|popup|modal|breadcrumb|widget|recommend|outbrain|taboola|"
                      r"paywall-?(banner|prompt)|sponsor|teaser|tags?-list|byline-?list|disqus|reklama|udostępnij", re.I)
LIKELY = re.compile(r"article|body|content|main|story|text|post|entry|artykul|tresc", re.I)
BOILERPLATE_LINE = re.compile(
    r"^(share|follow us|read more|advertisement|advertisements|reklama|czytaj więcej|zobacz także|zobacz też|related:|sign up|"
    r"subscribe|newsletter|copyright|©|all rights reserved|we use cookies|cookies?\b|udostępnij|tagi:|więcej na ten temat|"
    r"most read|trending|recommended|podobne artykuły|by\s+\w+(\s+\w+){0,3}$|autor:|tekst:)", re.I)
BYLINE_CLASS = re.compile(r"byline|author|dateline|timestamp|published|posted-on|kicker", re.I)
ARTICLE_TYPES = ("article", "newsarticle", "reportagenewsarticle", "blogposting", "analysisnewsarticle", "opinionnewsarticle",
                 "liveblogposting", "webpage", "report")


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "dropped")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children: list = []  # Node or str
        self.dropped = False

    def classid(self) -> str:
        return f"{self.attrs.get('class', '')} {self.attrs.get('id', '')}".strip()

    def text(self) -> str:
        """Text of this subtree. Iterative: hostile markup can be nested far deeper than the recursion limit."""
        if self.dropped:
            return ""
        out: list[str] = []
        stack = [iter(self.children)]
        while stack:
            for c in stack[-1]:
                if isinstance(c, str):
                    out.append(c)
                elif not c.dropped:
                    stack.append(iter(c.children))
                    break
            else:
                stack.pop()
        return "".join(out)

    def link_text_len(self) -> int:
        if self.dropped:
            return 0
        total, stack = 0, [self]
        while stack:
            n = stack.pop()
            if n.dropped:
                continue
            if n.tag == "a":
                total += len(n.text())
                continue
            stack.extend(c for c in n.children if isinstance(c, Node))
        return total

    def walk(self):
        """Every live descendant, document order, without recursion."""
        stack = [iter(self.children)]
        while stack:
            for c in stack[-1]:
                if isinstance(c, Node) and not c.dropped:
                    yield c
                    stack.append(iter(c.children))
                    break
            else:
                stack.pop()


MAX_DEPTH = 64         # nesting deeper than this is flattened: a deeper element becomes a sibling of the deepest one
MAX_NODES = 120_000    # elements beyond this are not built (their text stays with the parent): nothing legitimate needs them
MAX_LD_NODES = 50_000  # JSON-LD objects looked at


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {}, None)
        self.cur = self.root
        self.depth = 0
        self.nodes = 0
        self.metas: list[dict] = []
        self.links: list[dict] = []
        self.jsonld: list[str] = []
        self.title = ""
        self.lang = ""
        self._in = None  # "title" | "ld"
        self._skipped: dict[str, int] = {}

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "meta":
            self.metas.append(a)
        elif tag == "link":
            self.links.append(a)
        elif tag == "html":
            self.lang = a.get("lang", "") or a.get("xml:lang", "")
        if tag == "title":
            self._in = "title"
        elif tag == "script" and "ld+json" in a.get("type", "").lower():
            self._in = "ld"
            self.jsonld.append("")
        if tag in VOID:
            return
        self.nodes += 1
        if self.nodes > MAX_NODES:
            self._skipped[tag] = self._skipped.get(tag, 0) + 1
            return   # no node: its text stays with the parent
        if self.depth >= MAX_DEPTH and self.cur.parent is not None:
            self.cur, self.depth = self.cur.parent, self.depth - 1   # flatten: the deepest element is closed implicitly
        n = Node(tag, a, self.cur)
        self.cur.children.append(n)
        self.cur = n
        self.depth += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self._skipped.get(tag):
            self._skipped[tag] -= 1
            if not self._skipped[tag]:
                del self._skipped[tag]
            if tag in ("title", "script"):
                self._in = None
            return
        n, hops = self.cur, 0
        while n is not None and n.tag != tag and hops <= MAX_DEPTH:
            n, hops = n.parent, hops + 1
        if n is None or n.parent is None or n.tag != tag:
            return  # stray end tag
        self.depth -= hops + 1
        self.cur = n.parent
        if tag in ("title", "script"):
            self._in = None

    def handle_data(self, data):
        if self._in == "title":
            self.title += data
        elif self._in == "ld":
            self.jsonld[-1] += data
        else:
            self.cur.children.append(data)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(s or "")).strip()


def _inside(n: Node, tag: str) -> bool:
    p = n.parent
    while p is not None:
        if p.tag == tag:
            return True
        p = p.parent
    return False


def _mark_dropped(root: Node) -> None:
    for n in list(root.walk()):
        if n.dropped:
            continue
        a = n.attrs
        hidden = ("hidden" in a or a.get("aria-hidden", "").lower() == "true"
                  or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", a.get("style", ""), re.I))
        ci = n.classid()
        unlikely = bool(UNLIKELY.search(ci)) and not LIKELY.search(ci) and n.tag not in ("html", "body", "article", "main")
        if n.tag in DROP or n.tag in BOILER_TAGS or hidden or unlikely:
            if n.tag in ("header", "footer") and _inside(n, "article"):
                continue  # an article's own header or footer can hold the byline and date
            n.dropped = True


def _block_score(text: str) -> float:
    return 1 + text.count(",") + min(len(text) / 100, 3)


def _pick_container(root: Node) -> Node:
    scores: dict[int, list] = {}

    def add(n: Node, s: float):
        e = scores.setdefault(id(n), [n, 0.0])
        e[1] += s

    for n in root.walk():
        if n.tag in ("p", "pre", "blockquote") or (n.tag == "div" and not any(isinstance(c, Node) and c.tag in BLOCKS for c in n.children)):
            t = _clean(n.text())
            if len(t) < 25:
                continue
            s = _block_score(t)
            if n.parent is not None:
                add(n.parent, s)
                if n.parent.parent is not None:
                    add(n.parent.parent, s / 2)
    best, best_s = None, 0.0
    for n, s in scores.values():
        if LIKELY.search(n.classid()):
            s += 25
        if n.tag in ("article", "main") or n.attrs.get("itemprop", "").lower() == "articlebody":
            s += 40
        total = len(_clean(n.text())) or 1
        s *= (1 - min(n.link_text_len() / total, 0.9))
        if s > best_s:
            best, best_s = n, s
    return best or root


def _blocks(container: Node) -> list[str]:
    out: list[str] = []
    for n in container.walk():
        if n.tag not in BLOCKS:
            continue
        if n.tag == "blockquote" and any(isinstance(c, Node) and c.tag in BLOCKS for c in n.children):
            continue  # its paragraphs are collected themselves
        if n.tag == "li" and _inside(n, "nav"):
            continue
        t = _clean(n.text())
        if not t:
            continue
        words = len(t.split())
        heading = n.tag in ("h2", "h3", "h4")
        if words < 3 and not heading:
            continue
        density = n.link_text_len() / max(1, len(t))
        if density > 0.8 or (density > 0.6 and words < 25):
            continue
        if BYLINE_CLASS.search(n.classid()) and words < 15:
            continue
        if BOILERPLATE_LINE.match(t) and words < 14:
            continue
        if out and out[-1] == t:
            continue
        out.append(t)
    return out


# --------------------------------------------------------------------------- metadata


def _meta(metas, *names) -> str:
    want = {n.lower() for n in names}
    for m in metas:
        key = (m.get("property") or m.get("name") or m.get("itemprop") or "").lower()
        if key in want and m.get("content", "").strip():
            return _clean(m["content"])
    return ""


def _iso(s: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s or "")
    return m.group(0) if m else ""


def _walk_ld(obj):
    """Every dict inside a JSON-LD value. Iterative and bounded: the value comes from the page."""
    stack, seen = [obj], 0
    while stack and seen < MAX_LD_NODES:
        o = stack.pop()
        if isinstance(o, list):
            stack.extend(reversed(o))
        elif isinstance(o, dict):
            seen += 1
            yield o
            stack.extend(v for v in reversed(list(o.values())) if isinstance(v, (dict, list)))


def _ld_name(v) -> str:
    out, stack, seen = [], [v], 0
    while stack and seen < MAX_LD_NODES:
        cur = stack.pop()
        seen += 1
        if isinstance(cur, str):
            s = _clean(cur)
            if s:
                out.append(s)
        elif isinstance(cur, dict):
            if isinstance(cur.get("name"), str):
                s = _clean(cur["name"])
                if s:
                    out.append(s)
        elif isinstance(cur, list):
            stack.extend(reversed(cur))
    return ", ".join(out)


def _jsonld(blobs: list[str]) -> dict:
    info: dict = {}
    for blob in blobs:
        try:
            data = json.loads(blob.strip())
        except (ValueError, RecursionError):
            continue
        for o in _walk_ld(data):
            t = o.get("@type")
            types = [x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)]
            if not any(x in ARTICLE_TYPES for x in types) and "isAccessibleForFree" not in o:
                continue
            if "isAccessibleForFree" in o and "free" not in info:
                v = o["isAccessibleForFree"]
                info["free"] = (v if isinstance(v, bool) else str(v).strip().lower() == "true")
            for key, dest in (("headline", "headline"), ("datePublished", "published"), ("dateModified", "modified"),
                              ("description", "description")):
                if isinstance(o.get(key), str) and dest not in info:
                    info[dest] = _clean(o[key])
            if o.get("author") and "author" not in info:
                info["author"] = _ld_name(o["author"])
            if o.get("publisher") and "site" not in info:
                info["site"] = _ld_name(o["publisher"])
    return info


def _looks_like_url(s: str) -> bool:
    return bool(re.match(r"^(https?:)?//", s.strip())) or s.strip().startswith("www.")


def extract(html: str, base_url: str = "") -> dict:
    tree = _Tree()
    try:
        tree.feed(html or "")
        tree.close()
    except (Exception, RecursionError):  # malformed or hostile markup must never crash a check
        pass
    root = tree.root
    ld = _jsonld(tree.jsonld)
    metas = tree.metas
    _mark_dropped(root)
    paragraphs = _blocks(_pick_container(root))
    # A page whose best container held almost nothing: fall back to every block in the document.
    if sum(len(p) for p in paragraphs) < 200:
        alt = _blocks(root)
        if sum(len(p) for p in alt) > sum(len(p) for p in paragraphs):
            paragraphs = alt
    h1 = next((_clean(n.text()) for n in root.walk() if n.tag == "h1" and _clean(n.text())), "")
    title_tag = _clean(tree.title)
    site = _meta(metas, "og:site_name", "application-name") or ld.get("site", "")
    title = _meta(metas, "og:title", "twitter:title") or ld.get("headline", "") or h1 or title_tag
    if site and title.lower().endswith(site.lower()) and len(title) > len(site) + 3:
        title = re.sub(r"\s*[|\-–—:]\s*$", "", title[: -len(site)]).strip() or title
    author = _meta(metas, "author", "article:author", "twitter:creator", "dc.creator", "parsely-author")
    if not author or _looks_like_url(author):
        author = ld.get("author", "") or next((_clean(n.text()) for n in root.walk()
                                               if n.attrs.get("rel") == "author" or n.attrs.get("itemprop") == "author"), "")
    if _looks_like_url(author):
        author = ""
    published_raw = (_meta(metas, "article:published_time", "og:article:published_time", "datepublished", "pubdate",
                           "publishdate", "date", "dc.date.issued", "dc.date", "parsely-pub-date", "sailthru.date")
                     or ld.get("published", "")
                     or next((n.attrs.get("datetime", "") for n in root.walk() if n.tag == "time" and n.attrs.get("datetime")), ""))
    modified_raw = _meta(metas, "article:modified_time", "og:updated_time", "datemodified", "lastmod") or ld.get("modified", "")
    canonical = next((urllib.parse.urljoin(base_url, l.get("href", "")) for l in tree.links
                      if "canonical" in l.get("rel", "").lower().split() and l.get("href")), "") or _meta(metas, "og:url")
    language = (tree.lang or _meta(metas, "og:locale", "content-language", "dc.language")).replace("_", "-").lower()
    text = "\n\n".join(paragraphs)
    signals = []
    if ld.get("free") is False:
        signals.append("structured data says the article is not free to read")
    if "noindex" in _meta(metas, "robots").lower():
        signals.append("page asks not to be indexed")
    return {
        "title": title, "headline_tag": title_tag, "author": author[:200], "published": _iso(published_raw),
        "published_raw": published_raw, "modified": _iso(modified_raw), "site": site, "canonical": canonical,
        "language": language, "description": _meta(metas, "og:description", "description", "twitter:description") or ld.get("description", ""),
        "og_type": _meta(metas, "og:type"), "text": text, "paragraphs": paragraphs, "chars": len(text),
        "free_to_read": ld.get("free"), "signals": signals,
    }
