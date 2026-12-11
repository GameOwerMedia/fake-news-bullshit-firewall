"""fnbf_guru_content - recycled free content: course material compared with public free sources by shingle similarity.

Inputs are the course side (curriculum lines, lesson titles, transcript samples the user pasted, each with its
location file:line) and free sources the agent found (YouTube transcripts of the same person, Wikipedia, open
courses, documentation), each with url, title, access date and text. Nothing is fetched here.

  containment = |course shingles found in the source| / |course shingles|   (how much of the item is in the source)
  jaccard     = |intersection| / |union|
Word 5-shingles for text (shorter items use their length, at least 3); lesson titles also get a token-set match
against the source's headings. A similarity is a lead, not proof of copying: the report lists both locations and
the free original with its link, so the user can see what he is paying for.
"""
from __future__ import annotations

import re
from pathlib import Path

K = 5
MIN_K = 3
SHOW_AT = 0.15
SIGNAL_AT = 0.30
SIGNAL_CAP = 0.80
TITLE_MATCH_AT = 0.6
TITLE_CONF = 0.20
STOP = set("a an the and or of to in on for with by is are be your you how what why from at as it this that our my "
           "i we do does can will into vs w i z na do jak co to si\u0119 o".split())
WORD_RX = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)?", re.U)


def tokens(text: str) -> list:
    return [w.lower() for w in WORD_RX.findall(text or "")]


def shingles(toks: list, k: int) -> set:
    if len(toks) < k:
        return {tuple(toks)} if toks else set()
    return {tuple(toks[i:i + k]) for i in range(len(toks) - k + 1)}


def items_from_file(path: str, kind: str) -> list:
    """Curriculum: one item per non-empty line. Transcript: one item per paragraph (blank-line separated)."""
    p = Path(path)
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    out = []
    if kind == "curriculum":
        for n, ln in enumerate(lines, 1):
            t = ln.strip(" -*\t0123456789.)")
            if t:
                out.append({"id": f"{p.name}:{n}", "location": f"{p.name}:{n}", "kind": "title", "text": t})
        return out
    buf, start = [], None
    for n, ln in enumerate(lines + [""], 1):
        if ln.strip():
            start = start or n
            buf.append(ln.strip())
        elif buf:
            out.append({"id": f"{p.name}:{start}", "location": f"{p.name}:{start}", "kind": "text", "text": " ".join(buf)})
            buf, start = [], None
    return out


def _excerpt(item_toks: list, src_toks: list, k: int) -> str:
    src = shingles(src_toks, k)
    for i in range(max(1, len(item_toks) - k + 1)):
        if tuple(item_toks[i:i + k]) in src:
            j = i
            while j + k < len(item_toks) and tuple(item_toks[j + 1:j + 1 + k]) in src:
                j += 1
            return " ".join(item_toks[i:j + k])[:240]
    return ""


def _headings(src: dict) -> list:
    hs = list(src.get("headings") or [])
    for ln in (src.get("text") or "").splitlines():
        s = ln.strip()
        if s.startswith("#") or (0 < len(s) <= 80 and not s.endswith(".")):
            hs.append(s.lstrip("# "))
    return hs


def compare(items: list, sources: list, k: int = K) -> dict:
    rows, signals, limits = [], [], []
    if not sources:
        limits.append("no free sources were given: find public free material (same person's videos, Wikipedia, open courses, docs) and rerun")
    src_tok = [(s, tokens(s.get("text", ""))) for s in sources]
    for it in items:
        it_t = tokens(it["text"])
        kk = max(MIN_K, min(k, len(it_t)))
        a = shingles(it_t, kk)
        best = None
        for s, st in src_tok:
            if not a or not st:
                continue
            b = shingles(st, kk)
            inter = len(a & b)
            cont = inter / len(a)
            jac = inter / len(a | b) if a | b else 0.0
            if cont >= SHOW_AT:
                row = {"item": it["location"], "item_text": it["text"][:200], "source_url": s.get("url"), "source_title": s.get("title"),
                       "accessed": s.get("accessed"), "containment": round(cont, 2), "jaccard": round(jac, 3), "k": kk,
                       "excerpt": _excerpt(it_t, st, kk)}
                rows.append(row)
                if best is None or cont > best["containment"]:
                    best = row
            if it.get("kind") == "title":
                ti = {w for w in it_t if w not in STOP}
                for h in _headings(s):
                    th = {w for w in tokens(h) if w not in STOP}
                    if ti and th and len(ti & th) / len(ti | th) >= TITLE_MATCH_AT:
                        signals.append({"kind": "TITLE_MATCH", "confidence": TITLE_CONF, "modality": None,
                                        "evidence": [f"{it['location']} '{it['text'][:80]}' ~ heading '{h[:80]}' at {s.get('url')}"],
                                        "note": "same lesson title in a free source: a lead"})
                        break
        if best and best["containment"] >= SIGNAL_AT:
            signals.append({"kind": "RECYCLED_CONTENT", "confidence": round(min(SIGNAL_CAP, best["containment"]), 2), "modality": None,
                            "evidence": [f"{best['item']} ~ {best['source_url']} (containment {best['containment']:.2f}, jaccard {best['jaccard']:.2f}, accessed {best['accessed']})"],
                            "note": "a similarity is a lead, not proof of copying"})
    rows.sort(key=lambda r: (-r["containment"], r["item"]))
    return {"matches": rows, "signals": signals, "limits": limits + ["only the material given was compared; paid lessons not seen were not checked"]}
