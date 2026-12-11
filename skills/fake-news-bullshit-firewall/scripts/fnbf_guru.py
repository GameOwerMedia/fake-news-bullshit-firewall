"""fnbf_guru - the guru module: courses and coaches that sell "make money with AI", read from public text. Offline, read-only.

Shared source of the Bullshit Firewall family. It was taken over from the Guru Bullshit Firewall (GBF, commit 7f27e308) and
is copied, with a repo prefix on the file names, into the Social Media Bullshit Firewall (smbf_guru*.py) and the Fake News
Bullshit Firewall (fnbf_guru*.py). It imports nothing from smbf_*, fnbf_* or gbf_*. What a host repository has (OCR, exiftool)
comes in through ``ctx`` (see fnbf_guru_shot); without it the module uses stdlib only.

    run(inputs, ctx=None) -> {"module": "guru", "status", "signals", "leads", "limits", "data"}

Inputs (all optional; at least one must be given or the status is NO_INPUT):
  text            the pasted sales page, post or bio text
  html            the saved page as HTML (the funnel map and the countdown scripts are read from it as source text)
  pages           the funnel in order: [{"url" or "file", "html" or "text", "captured": "YYYY-MM-DD"}]
  archive         public web-archive captures of the price: [{"date", "url", "price", "anchor"}]
  screenshots     income screenshots: [{"file", "ocr_text", "claimed_date", "compare": [files]}]
  content_items   the course side: [{"id", "location", "kind": "title"|"text", "text"}]
  content_sources free public sources found by hand: [{"url", "title", "accessed", "text"}]
  testimonials    [{"id", "name", "text", "date", "site", "funnel", "photo", "link"}] with "base_dir" for the photo files
  bio, products, links   the coach's bio, the product list the reader saw and the links of the pages
  location        a label for the evidence ("page", "post", a file name)

The module never buys, signs up, logs in, clicks or submits a form; a step that asks for an email or a card ends the funnel
map. A result is evidence with a confidence, never a verdict, and never financial advice. The GBF scale parts (income,
content, testimonials, urgency_funnel, business_model, terms) are not a scale of the host repository: the host reads the
signals and weighs them in its own way.
"""
from __future__ import annotations

import hashlib

import fnbf_guru_business
import fnbf_guru_content
import fnbf_guru_domains
import fnbf_guru_funnel
import fnbf_guru_money
import fnbf_guru_shot
import fnbf_guru_testimonials

MODULE = "guru"
SOURCE_VERSION = "1"
STATUSES = ("OK", "SKIPPED", "BLOCKED_BY_SITE", "NO_INPUT", "FAILED")
NOT_ADVICE = "Evidence and leads about how a course is sold, never financial advice and never an accusation of a person."


def signal_id(kind: str, evidence) -> str:
    """Stable id: the same kind with the same evidence always gets the same id, so a scorer counts it once."""
    body = str(kind) + "\x1f" + "\x1e".join(str(e) for e in (evidence or []))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def _signal(s: dict) -> dict:
    ev = [str(e) for e in (s.get("evidence") or [])]
    return {"id": signal_id(s.get("kind"), ev), "kind": s.get("kind"), "confidence": round(float(s.get("confidence") or 0.0), 4),
            "modality": s.get("modality"), "evidence": ev, "note": s.get("note") or ""}


def _lead(label: str, plan: str) -> dict:
    return {"label": label, "url_or_plan": plan, "manual": True}


def run(inputs: dict | None, ctx: dict | None = None) -> dict:
    inputs = inputs if isinstance(inputs, dict) else {}
    ctx = ctx or {}
    loc = str(inputs.get("location") or "text")
    text = inputs.get("text") if isinstance(inputs.get("text"), str) else ""
    html = inputs.get("html") if isinstance(inputs.get("html"), str) else ""
    pages = [p for p in (inputs.get("pages") or []) if isinstance(p, dict)]
    shots = [x for x in (inputs.get("screenshots") or []) if isinstance(x, dict)]
    items = [x for x in (inputs.get("content_items") or []) if isinstance(x, dict)]
    sources = [x for x in (inputs.get("content_sources") or []) if isinstance(x, dict)]
    testimonials = [x for x in (inputs.get("testimonials") or []) if isinstance(x, dict)]
    bio = inputs.get("bio") if isinstance(inputs.get("bio"), str) else ""
    products = inputs.get("products") if isinstance(inputs.get("products"), list) else None
    links = inputs.get("links") if isinstance(inputs.get("links"), list) else None
    if not (text or html or pages or shots or items or testimonials or bio or products or links):
        return {"module": MODULE, "status": "NO_INPUT", "signals": [], "leads": [],
                "limits": ["nothing to read: give the text of the sales page or post, saved funnel pages, a screenshot, course material or testimonials"],
                "data": {"source_version": SOURCE_VERSION, "not_advice": NOT_ADVICE}}
    raw, leads, limits, data = [], [], [], {"source_version": SOURCE_VERSION, "not_advice": NOT_ADVICE}

    page_text = " ".join(fnbf_guru_funnel.parse(str(p.get("html") or p.get("text") or ""))["text"] for p in pages)
    main_text = text or (fnbf_guru_funnel.parse(html)["text"] if html else "") or page_text.strip() or bio
    if main_text:
        money = fnbf_guru_money.analyze(main_text, location=loc)
        raw += money["signals"]
        data["money"] = {"ids": money["ids"], "categories": money["categories"], "confidence": money["confidence"],
                         "absence": money["absence"], "returns": [r["flag"] for r in money["returns"] if r["flag"]]}
        data["claim_drafts"] = [{"text": c["text"], "location": c["location"], "category": c["category"]}
                                for c in fnbf_guru_money.draft_promises(main_text, location=loc)]
        if money["hits"] or money["returns"]:
            leads.append(_lead("regulator and consumer-protection notices", str(money["regulator_leads"])))

    funnel_pages = pages or ([{"url": loc, "html": html or text}] if (html or text) else [])
    if funnel_pages:
        fn = fnbf_guru_funnel.analyze(funnel_pages, archive=inputs.get("archive") if isinstance(inputs.get("archive"), list) else None)
        raw += fn["signals"]
        data["funnel"] = {"steps": fn["steps"], "forms": fn["forms"], "end_of_map": fn["end_of_map"], "price_ladder": fn["price_ladder"]}
        limits += fn["limits"]

    biz_text = bio or main_text
    if biz_text or products or links:
        biz = fnbf_guru_business.analyze(bio=biz_text, products=products, links=links)
        raw += biz["signals"]
        data["business"] = {"money_products": biz["money_products"]}
        leads += [_lead(x["kind"], x["where"]) for x in biz["leads"]]
        limits += biz["limits"]

    if items:
        content = fnbf_guru_content.compare(items, sources)
        raw += content["signals"]
        data["content_matches"] = content["matches"][:20]
        limits += content["limits"]

    if testimonials:
        tm = fnbf_guru_testimonials.analyze(testimonials, base_dir=inputs.get("base_dir"))
        raw += tm["signals"]
        data["testimonials"] = {"duplicate_groups": tm["duplicate_groups"], "items": tm["items"]}
        leads += [_lead("reverse image search", p) for p in tm["reverse_image_plan"]]
        limits += tm["limits"]

    shot_results = []
    for sh in shots:
        res = fnbf_guru_shot.analyze(str(sh.get("file") or ""), ocr_text=sh.get("ocr_text"), claimed_date=sh.get("claimed_date"),
                                   compare=sh.get("compare") or (), ctx=ctx, use_exiftool=bool(ctx.get("exiftool")))
        raw += res["signals"]
        limits += res["limits"]
        leads += [_lead("reverse image search", p) for p in res.get("reverse_image_plan") or []]
        shot_results.append({k: res.get(k) for k in ("file", "status", "sha256", "format", "checks", "dhash", "comparisons", "money")})
        if res.get("status") == "OK" and res.get("money"):
            data["money_from_screenshot"] = res["money"]
    if shot_results:
        data["screenshots"] = shot_results

    texts = [t for t in (text, html, bio) if t] + [str(p.get("html") or p.get("text") or "") for p in pages]
    page_links = [str(p["url"]) for p in pages if str(p.get("url") or "").startswith(("http://", "https://"))]
    doms = fnbf_guru_domains.collect(texts, [*(str(x if not isinstance(x, dict) else x.get("url") or "") for x in (links or [])), *page_links])
    data["domains"] = doms
    data["handles"] = fnbf_guru_domains.handles(texts)
    data["block_list"] = fnbf_guru_domains.block_list(doms)

    seen, signals = set(), []
    for s in raw:
        sig = _signal(s)
        if sig["id"] not in seen:
            seen.add(sig["id"])
            signals.append(sig)
    limits.append("pattern hits are leads, not a verdict about a person; nothing was clicked, submitted or bought")
    limits = list(dict.fromkeys(limits))
    return {"module": MODULE, "status": "OK", "signals": signals, "leads": leads, "limits": limits, "data": data}


def blocklist(result: dict, fmt: str = "txt") -> str:
    """The local block list of the domains seen in the funnel, as text for the user's own screen (nothing is reported or blocked)."""
    return fnbf_guru_domains.export(((result or {}).get("data") or {}).get("block_list") or [], fmt)
