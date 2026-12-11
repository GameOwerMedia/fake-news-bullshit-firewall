"""fnbf_guru_funnel - the funnel map from PUBLIC pages as text: prices, timers, scarcity, bumps, upsells, trials, refund terms.

Input: pages the host repository fetched or the user saved (HTML or text), in funnel order, each with a url or
file name and an optional capture date; optional archive history of the price ([{"date", "url", "price", "anchor"}]
from public web-archive captures the agent looked up by hand). Countdown scripts are read as source text: a deadline
kept in localStorage, sessionStorage or a cookie, or set to "now + N minutes" on every load, is an evergreen timer that
resets per visitor; a constant date is a fixed deadline. Forms are listed (action, method, field names) and NEVER
submitted; a step that asks for an email or a card is the end of the map. This module has no network code at all.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_rules(path: Path | None = None) -> dict:
    p = path or HERE / "rules" / "funnel.json"
    if not p.is_file():
        p = Path(sys.prefix) / "share" / __name__.partition("_")[0] / "rules" / "funnel.json"
    r = json.loads(p.read_text(encoding="utf-8"))
    r["_rx"] = {k: re.compile(v, re.I) for k, v in r.items() if isinstance(v, str) and k not in ("schema", "name", "note")}
    return r


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts, self.text, self.links, self.forms = [], [], [], []
        self._in_script = self._skip = False
        self._buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self._in_script, self._buf = True, []
        elif tag == "style":
            self._skip = True
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "form":
            self.forms.append({"action": a.get("action") or "", "method": (a.get("method") or "get").lower(), "fields": []})
        elif tag in ("input", "select", "textarea") and self.forms:
            name = a.get("name") or a.get("id") or a.get("type") or tag
            if (a.get("type") or "").lower() not in ("hidden", "submit", "button"):
                self.forms[-1]["fields"].append(f"{name}:{(a.get('type') or tag).lower()}")

    def handle_endtag(self, tag):
        if tag == "script":
            self.scripts.append("".join(self._buf))
            self._in_script = False
        elif tag == "style":
            self._skip = False

    def handle_data(self, data):
        if self._in_script:
            self._buf.append(data)
        elif not self._skip and data.strip():
            self.text.append(data.strip())


def parse(html: str) -> dict:
    p = _Page()
    try:
        p.feed(html or "")
        p.close()
    except Exception:  # a broken page is still data; keep what was read
        pass
    return {"scripts": p.scripts, "text": " ".join(p.text), "links": p.links, "forms": p.forms}


def amount(s: str) -> float | None:
    s = s.strip().rstrip(".,")
    m = re.match(r"^(\d{1,3}(?:[ ,.]\d{3})*|\d+)(?:[.,](\d{2}))?$", s)
    if not m:
        return None
    return float(re.sub(r"[ ,.]", "", m.group(1)) + ("." + m.group(2) if m.group(2) else ""))


def timers(scripts: list, loc: str, r: dict) -> list:
    rx = r["_rx"]
    out = []
    for i, src in enumerate(scripts, 1):
        if not rx["timer_words"].search(src):
            continue
        stored = rx["storage"].search(src)
        now = rx["now_expr"].search(src)
        fixed = rx["fixed_date"].search(src)
        vendor = rx["evergreen_vendor"].search(src)
        if (stored and now) or vendor:
            out.append({"where": f"{loc} script#{i}", "kind": "EVERGREEN", "reason": "deadline kept per visitor (" + (stored.group(0) if stored else vendor.group(0)) + ") and computed from the current time"})
        elif now and not fixed and re.search(r"(?:Date\.now\(\)|getTime\(\))\s*\+\s*\(?\s*\d", src):
            out.append({"where": f"{loc} script#{i}", "kind": "PER_LOAD", "reason": "deadline = now + a fixed offset on every page load: it resets on reload"})
        elif fixed:
            out.append({"where": f"{loc} script#{i}", "kind": "FIXED", "reason": f"constant deadline {fixed.group(1) or fixed.group(2)}"})
    return out


def analyze(pages: list, archive: list | None = None, rules: dict | None = None) -> dict:
    r = rules or load_rules()
    rx, conf = r["_rx"], r["confidence"]
    steps, signals, forms, all_timers = [], [], [], []
    prices, anchors, scarcity_seen = [], [], []
    end_of_map = None

    def sig(kind, ckey, ev, note=""):
        signals.append({"kind": kind, "confidence": conf[ckey], "modality": None, "evidence": ev, "note": note})

    for n, pg in enumerate(pages, 1):
        loc = pg.get("url") or pg.get("file") or f"step{n}"
        d = parse(pg.get("html") or pg.get("text") or "")
        text = d["text"] if d["text"] else (pg.get("text") or "")
        tm = timers(d["scripts"], loc, r)
        all_timers += tm
        step = {"step": n, "where": loc, "captured": pg.get("captured"), "prices": [], "anchors": [], "timers": tm,
                "scarcity": [], "bumps": [], "upsell_links": [], "trial": [], "cancellation": [], "refund_terms": [], "forms": []}
        for m in rx["anchor"].finditer(text):
            v = amount(m.group(1))
            if v:
                step["anchors"].append(v)
                anchors.append((loc, v, m.group(0)))
        for m in rx["current"].finditer(text):
            v = amount(m.group(1))
            if v:
                step["prices"].append(v)
                prices.append((loc, v))
        for m in rx["scarcity"].finditer(text):
            num = next(g for g in m.groups() if g)
            step["scarcity"].append(m.group(0))
            scarcity_seen.append((loc, pg.get("captured"), int(num), m.group(0)))
        for src in d["scripts"]:
            if rx["random_scarcity"].search(src):
                sig("STATIC_SCARCITY", "RANDOM_SCARCITY", [f"{loc}: the number of spots left is computed with Math.random in the page script"], "the counter is generated, not counted")
                break
        step["bumps"] = [m.group(0) for m in rx["order_bump"].finditer(text)][:5]
        step["upsell_links"] = [h for h in d["links"] if rx["upsell_link"].search(h)][:10]
        step["trial"] = [m.group(0) for m in rx["trial"].finditer(text)][:5]
        step["cancellation"] = [m.group(0) for m in rx["cancellation"].finditer(text)][:5]
        refund = [m.group(0) for m in rx["refund_impossible"].finditer(text)][:5]
        step["refund_terms"] = refund + [m.group(0) for m in rx["no_refund"].finditer(text)][:3]
        guarantee = rx["guarantee"].search(text)
        for f in d["forms"]:
            sens = [x for x in f["fields"] if rx["sensitive_fields"].search(x)]
            rec = {"step": n, "action": f["action"], "method": f["method"], "fields": f["fields"], "asks_for": sens, "submitted": False}
            forms.append(rec)
            step["forms"].append(rec)
            if sens and end_of_map is None:
                end_of_map = f"step {n} ({loc}) asks for {', '.join(sens)}: the map stops here and no form is ever submitted"
        if step["bumps"]:
            sig("ORDER_BUMP", "ORDER_BUMP", [f"{loc}: '{b}'" for b in step["bumps"][:3]])
        if step["trial"]:
            sig("TRIAL_TO_SUBSCRIPTION", "TRIAL_TO_SUBSCRIPTION", [f"{loc}: '{t}'" for t in step["trial"][:3]])
        if step["cancellation"]:
            sig("CANCELLATION_FRICTION", "CANCELLATION_FRICTION", [f"{loc}: '{c}'" for c in step["cancellation"][:3]])
        if refund:
            sig("REFUND_IMPOSSIBLE_CONDITION", "REFUND_IMPOSSIBLE_CONDITION", [f"{loc}: '{x}'" for x in refund[:3]],
                "a guarantee with conditions most buyers cannot meet" if guarantee else "")
            if guarantee:
                sig("GUARANTEE_FINE_PRINT", "GUARANTEE_FINE_PRINT", [f"{loc}: '{guarantee.group(0)}' next to '{refund[0]}'"])
        if [m for m in rx["no_refund"].finditer(text)]:
            sig("NO_REFUND", "NO_REFUND", [f"{loc}: '{rx['no_refund'].search(text).group(0)}'"])
        steps.append(step)
        if end_of_map:
            break
    for t in all_timers:
        if t["kind"] == "EVERGREEN":
            sig("EVERGREEN_TIMER", "EVERGREEN_TIMER_STORED", [f"{t['where']}: {t['reason']}"], "the countdown resets for every visitor")
        elif t["kind"] == "PER_LOAD":
            sig("EVERGREEN_TIMER", "EVERGREEN_TIMER_PER_LOAD", [f"{t['where']}: {t['reason']}"])
    upsells = [(s["where"], h) for s in steps for h in s["upsell_links"]]
    if upsells:
        sig("UPSELL_CHAIN", "UPSELL_CHAIN", [f"{w}: link {h}" for w, h in upsells[:5]])
    # scarcity across captures
    caps = [(c, num) for _, c, num, _ in scarcity_seen if c]
    if len({c for c, _ in caps}) >= 2 and len({num for _, num in caps}) == 1:
        sig("STATIC_SCARCITY", "STATIC_SCARCITY", [f"'{scarcity_seen[0][3]}' on {len({c for c, _ in caps})} captures from {min(c for c, _ in caps)} to {max(c for c, _ in caps)}"],
            "the same number of spots on different days")
    elif scarcity_seen:
        sig("SCARCITY_CLAIM", "SCARCITY_CLAIM", [f"{scarcity_seen[0][0]}: '{scarcity_seen[0][3]}' (one capture: not verifiable)"])
    # price ladder against the archive
    hist = [h for h in archive or [] if isinstance(h, dict) and h.get("price") is not None]
    ladder = {"anchors": sorted({a for _, a, _ in anchors}), "prices": sorted({p for _, p in prices}), "archive_points": len(hist)}
    if anchors and len(hist) >= r["archive_min_points"]:
        seen = {float(h["price"]) for h in hist}
        for loc, a, txt in anchors:
            if a not in seen:
                sig("PRICE_ANCHOR_UNSUPPORTED", "PRICE_ANCHOR_UNSUPPORTED",
                    [f"{loc}: '{txt}' but {len(hist)} archive captures ({min(h['date'] for h in hist)} to {max(h['date'] for h in hist)}) show only {', '.join(f'{p:g}' for p in sorted(seen))}"],
                    "the 'normal' price was never seen as a price")
                break
        dates = sorted(dt.date.fromisoformat(h["date"][:10]) for h in hist)
        if len(seen) == 1 and (dates[-1] - dates[0]).days >= r["permanent_discount_days"] and prices and prices[0][1] in seen:
            sig("PERMANENT_DISCOUNT", "PERMANENT_DISCOUNT", [f"the 'today only' price {prices[0][1]:g} was the price on every capture for {(dates[-1] - dates[0]).days} days"])
    elif anchors:
        ladder["note"] = "no archive history given: look the page up in a public web archive by hand and pass --archive"
    return {"steps": steps, "timers": all_timers, "forms": forms, "price_ladder": ladder, "end_of_map": end_of_map or "no step asked for an email or a card in the pages given",
            "signals": signals, "limits": ["mapped from the pages given, as text; nothing was clicked, submitted or bought"]}
