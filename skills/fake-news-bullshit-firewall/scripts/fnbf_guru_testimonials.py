"""fnbf_guru_testimonials - testimonial forensics from the testimonials the user or the agent collected (JSON), offline.

Input: [{"id", "name", "text", "date" (YYYY-MM-DD), "source_url", "site", "funnel", "photo" (local file), "link" (public profile)}].
Checks (rules/testimonials.json): the same text on several sites or under several names (shingle Jaccard), template
wording, burst dates, identities that cannot be checked (first name + initial, no link), the same "student" in several
funnels, the same photo under different names (perceptual hash of local files, never a face match), and AI-generator
names in a photo's metadata (an AI media signal, modality media). Video testimonials by hired actors and stock photos
are a MANUAL reverse-image lead: the module never identifies a person from a face and never contacts anyone.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import fnbf_guru_content
import fnbf_guru_shot

HERE = Path(__file__).resolve().parent


def load_rules(path: Path | None = None) -> dict:
    import sys
    p = path or HERE / "rules" / "testimonials.json"
    if not p.is_file():
        p = Path(sys.prefix) / "share" / __name__.partition("_")[0] / "rules" / "testimonials.json"
    return json.loads(p.read_text(encoding="utf-8"))


def _date(x):
    try:
        return dt.date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def analyze(items: list, base_dir: str | None = None, rules: dict | None = None) -> dict:
    r = rules or load_rules()
    conf = r["confidence"]
    base = Path(base_dir) if base_dir else Path.cwd()
    signals, per = [], {str(it.get("id")): [] for it in items}
    k = r["shingle_k"]
    sh = {str(it.get("id")): fnbf_guru_content.shingles(fnbf_guru_content.tokens(it.get("text", "")), k) for it in items}

    def sig(kind, c, ev, note="", modality=None):
        signals.append({"kind": kind, "confidence": c, "modality": modality, "evidence": ev, "note": note})

    # same text on several sites or names
    ids = list(sh)
    groups, seen = [], set()
    for i, a in enumerate(ids):
        if a in seen or not sh[a]:
            continue
        g = [a]
        for b in ids[i + 1:]:
            if b not in seen and sh[b] and len(sh[a] & sh[b]) / len(sh[a] | sh[b]) >= r["near_duplicate_jaccard"]:
                g.append(b)
        if len(g) > 1:
            seen.update(g)
            groups.append(g)
            for x in g:
                per[x].append("duplicate text")
            by = {x: next(it for it in items if str(it.get("id")) == x) for x in g}
            names = {str(by[x].get("name")) for x in g}
            sites = {str(by[x].get("site") or by[x].get("source_url")) for x in g}
            sig("TESTIMONIAL_DUPLICATE", conf["TESTIMONIAL_DUPLICATE"],
                [f"{' ~ '.join(g)}: near-identical text, {len(names)} name(s), {len(sites)} site(s)"])
    # template wording
    rx = [re.compile(p, re.I) for p in r["template_phrases"]]
    templ = []
    for it in items:
        hits = [m.group(0) for p in rx for m in [p.search(it.get("text", ""))] if m]
        if hits:
            templ.append((str(it.get("id")), hits))
            per[str(it.get("id"))].append("template wording: " + ", ".join(hits[:3]))
    if templ:
        many = len(templ) >= 3 and len(templ) / max(1, len(items)) >= 0.5
        sig("TESTIMONIAL_TEMPLATE", conf["TESTIMONIAL_TEMPLATE_MANY" if many else "TESTIMONIAL_TEMPLATE_ONE"],
            [f"{i}: '{h[0]}'" for i, h in templ][:8], "real customers use cliches too; many of them together is the lead")
    # burst dates
    dates = sorted(d for d in (_date(it.get("date")) for it in items) if d)
    b = r["burst"]
    if len(dates) >= b["min_items"]:
        best = 0
        for i, d in enumerate(dates):
            best = max(best, sum(1 for e in dates[i:] if (e - d).days <= b["window_days"]))
        if best / len(dates) >= b["share"]:
            sig("TESTIMONIAL_BURST", conf["TESTIMONIAL_BURST"], [f"{best} of {len(dates)} dated testimonials within {b['window_days']} days"])
    # unverifiable identities
    nrx = re.compile(r["unverifiable_name"], re.I if False else 0)
    unv = [str(it.get("id")) for it in items if not it.get("link") and (not it.get("name") or nrx.match(str(it.get("name")).strip()) or str(it.get("name")).strip().lower() in ("anonymous", "student"))]
    for x in unv:
        per[x].append("identity cannot be checked (no public link, partial name)")
    if items and len(unv) / len(items) >= 0.5:
        sig("TESTIMONIAL_UNVERIFIABLE", conf["TESTIMONIAL_UNVERIFIABLE"], [f"{len(unv)} of {len(items)} testimonials: partial name and no public link"])
    # same student in several funnels
    by_name = {}
    for it in items:
        if it.get("name") and it.get("funnel"):
            by_name.setdefault(str(it["name"]).strip().lower(), set()).add(str(it["funnel"]))
    for name, fun in sorted(by_name.items()):
        if len(fun) > 1:
            sig("TESTIMONIAL_SAME_STUDENT", conf["TESTIMONIAL_SAME_STUDENT"], [f"the same name appears in {len(fun)} funnels: {', '.join(sorted(fun))}"],
                "a lead: the same person can buy two courses; check the stories for contradictions")
    # photos: reuse under another name, AI generator metadata
    hashes, plan = [], []
    for it in items:
        ph = it.get("photo")
        if not ph:
            continue
        p = (base / ph) if not Path(ph).is_absolute() else Path(ph)
        if not p.is_file():
            per[str(it.get("id"))].append("photo file not found")
            continue
        facts = fnbf_guru_shot.file_facts(str(p), use_exiftool=False)
        h = fnbf_guru_shot.dhash(str(p))
        if h:
            hashes.append((str(it.get("id")), str(it.get("name")), h))
        if facts["ai_generator_hint"]:
            sig("AI_HEADSHOT", conf["AI_HEADSHOT_METADATA"], [f"{it.get('id')} photo {p.name}: metadata names '{facts['ai_generator_hint']}'"],
                "an AI-generation signal is evidence with a confidence, never a verdict", modality="media")
        plan.append(f"{it.get('id')}: upload {p.name} yourself to a reverse-image search (lens.google.com, tineye.com) to see if it is a stock photo; never use it to identify the person")
    for i, (a, an, ah) in enumerate(hashes):
        for bb, bn, bh in hashes[i + 1:]:
            if an != bn and fnbf_guru_shot.hamming(ah, bh) <= r["photo_dhash_match"]:
                sig("TESTIMONIAL_PHOTO_REUSE", conf["TESTIMONIAL_PHOTO_REUSE"], [f"{a} ({an}) and {bb} ({bn}): same photo, dHash distance {fnbf_guru_shot.hamming(ah, bh)}"],
                    "an image comparison, not a face match")
    return {"items": [{"id": i, "flags": f} for i, f in per.items()], "duplicate_groups": groups, "signals": signals,
            "reverse_image_plan": plan, "limits": ["only the testimonials given were checked", "the module never identifies a person from a face"]}
