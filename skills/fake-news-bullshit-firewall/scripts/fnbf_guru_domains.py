"""fnbf_guru_domains - domains and accounts seen in the funnel, and the LOCAL block list export.

Extracts hosts from links and page text, gives each a role (sales page, checkout, affiliate, tracking, other) and
writes block lists the user can act on himself: plain list, one domain per line and uBlock-style filters. Nothing is ever
reported, flagged or blocked on a platform; the export is a file for the user's own screen. The header lines of the export
keep the name "GBF" on purpose, so that the files stay compatible with the Guru Bullshit Firewall the module comes from.
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

URL_RX = re.compile(r"https?://[^\s\"'<>)]+", re.I)
ROLE_RX = (
    ("checkout", re.compile(r"checkout|pay|cart|order|billing", re.I)),
    ("affiliate", re.compile(r"[?&](?:ref|aff|affiliate|referral|subid)=|/go/|/recommends/", re.I)),
    ("tracking", re.compile(r"pixel|track|analytics|click\.|clk\.|utm_", re.I)),
)
HANDLE_RX = re.compile(r"(?<![\w@.])@([A-Za-z0-9_]{3,30})\b")
# platforms and link shorteners are never put on a block list built from a funnel: the page that links to them is the subject
PLATFORMS = frozenset({"x.com", "twitter.com", "t.co", "facebook.com", "fb.com", "instagram.com", "tiktok.com", "youtube.com", "youtu.be",
                       "linkedin.com", "threads.net", "reddit.com", "t.me", "telegram.org", "wa.me", "whatsapp.com", "discord.gg",
                       "google.com", "bit.ly", "tinyurl.com", "goo.gl", "ow.ly", "is.gd", "cutt.ly", "lnkd.in"})


def host(url: str) -> str:
    try:
        h = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def collect(texts: list, links: list | None = None) -> list:
    urls = list(links or [])
    for t in texts:
        urls += URL_RX.findall(t or "")
    seen = {}
    for u in urls:
        h = host(u)
        if not h:
            continue
        role = next((r for r, rx in ROLE_RX if rx.search(u)), "page")
        d = seen.setdefault(h, {"domain": h, "roles": set(), "examples": []})
        d["roles"].add(role)
        if len(d["examples"]) < 3:
            d["examples"].append(u[:160])
    return [{"domain": d["domain"], "roles": sorted(d["roles"]), "examples": d["examples"]} for d in sorted(seen.values(), key=lambda x: x["domain"])]


def handles(texts: list) -> list:
    out = []
    for t in texts:
        for m in HANDLE_RX.finditer(t or ""):
            if m.group(1) not in out:
                out.append(m.group(1))
    return out


def block_list(doms: list) -> list:
    """Entries {type, value, reason} for the domains of a funnel, for export(); platforms and shorteners are left out.
    Accounts are never added automatically: a person decides who goes on his own list."""
    out = []
    for d in doms:
        name = d["domain"]
        if name in PLATFORMS or any(name.endswith("." + x) for x in PLATFORMS):
            continue
        out.append({"type": "domain", "value": name, "reason": "seen in the funnel as " + ", ".join(d["roles"])})
    return out


LABEL_RX = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def public_domain(value) -> str:
    """The lower-cased ASCII (IDNA) form of a public domain name, or "" when the value is not one.
    Not accepted: IP literals (v4 or v6), an empty label, an underscore or any other character than letters, digits and
    hyphen in a label, a single label, a label over 63 characters, a label that starts or ends with a hyphen."""
    if not isinstance(value, str):
        return ""
    try:
        name = value.strip().lower().encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError):
        return ""
    labels = name.split(".")
    if len(labels) < 2 or not all(LABEL_RX.fullmatch(x) for x in labels):
        return ""
    try:
        ipaddress.ip_address(name)
        return ""
    except ValueError:
        pass
    return "" if labels[-1].isdigit() else name


def export(block_list: list, fmt: str = "txt") -> str:
    """Block list entries [{type, value, reason}] -> text. fmt: txt, domains or ublock. Accounts only appear in txt.
    The domains format holds only valid public domain names (see public_domain)."""
    doms = sorted({b["value"] for b in block_list if b.get("type") == "domain"})
    if fmt == "domains":
        names = sorted({n for n in map(public_domain, doms) if n})
        return "# GBF local block list: one domain per line\n" + "".join(f"{d}\n" for d in names)
    if fmt == "ublock":
        return "! GBF local block list (uBlock filters); import it yourself\n" + "".join(f"||{d}^\n" for d in doms)
    lines = ["# GBF local block list: evidence in the report; nothing was reported or blocked on any platform"]
    lines += [f"{b['type']}\t{b['value']}\t{b.get('reason', '')}" for b in block_list]
    return "\n".join(lines) + "\n"
