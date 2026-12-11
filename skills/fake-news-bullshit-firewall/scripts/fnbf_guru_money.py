"""fnbf_guru_money - the shared money-claims rule pack (bf.rulepack/1, money-claims v1), applied exactly as the file says.

Shared source of the Bullshit Firewall family (module guru, also the engine of the SMBF module money). The pack lives
verbatim in rules/money-claims.json (copied from the family's shared folder, never edited here; its sha256 is recorded
in docs/shared-rules.md and tested). The pack itself has no golden vectors, so the golden file
tests/fixtures/money_golden.v1.json defines them (12 vectors, taken over from GBF); every family member that applies the
pack replays the same vectors, so the same claim gets the same answer everywhere. The algorithm below is written down
step by step in docs/shared-rules.md.

  1. every pattern of the pack, in pack order, with flag "i" = case-insensitive; every non-overlapping match is a hit;
  2. raw confidence = 1 - product(1 - weight) over the DISTINCT pattern ids hit;
  3. caps from the pack note: hits in one category at most 0.40, in two or more independent categories at most 0.70;
     0.85 or more only with a hard fact supplied by the caller (arithmetic that does not reconcile, a reused
     screenshot, a regulator warning-list entry): then the confidence is max(0.85, min(raw, 0.95));
  4. return plausibility (pack thresholds): a stated return per month (a week counts x4, a day x30) above 10% is
     MONEY_RETURN_IMPLAUSIBLE 0.60, above 30% MONEY_RETURN_EXTREME 0.80; the claim is flagged, not the person;
  5. absence flags of the pack (NO_RISK_DISCLOSURE, NO_TIMEFRAME_OR_DRAWDOWN, NO_THIRD_PARTY_RECORD);
  6. one signal per category hit (confidence = that category's own combined weight, at most 0.40), plus
     MONEY_UNVERIFIABLE 0.30 for NO_THIRD_PARTY_RECORD.
Leads and evidence, never a verdict and never financial advice.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK_NAME = "money-claims.json"
PACK_VERSION = 1
PACK_SHA256 = "2a5148c54ca9394432a94ac9ff3ab2b253b4b4a99366b9c95622bad364b8026f"

SINGLE_CATEGORY_CAP = 0.40
MULTI_CATEGORY_CAP = 0.70
HARD_FACT_FLOOR = 0.85
HARD_FACT_CAP = 0.95
UNVERIFIABLE_CONF = 0.30
DAYS_PER_MONTH = 30
WEEKS_PER_MONTH = 4

CATEGORY_SIGNAL = {
    "income_claim": "MONEY_INCOME_CLAIM", "guarantee": "MONEY_GUARANTEE", "trading_signals": "MONEY_SIGNAL_SELLING",
    "gain_proof": "MONEY_GAIN_SCREENSHOT", "pressure": "MONEY_PRESSURE", "affiliate": "MONEY_AFFILIATE",
    "advance_fee": "MONEY_ADVANCE_FEE", "pyramid": "MONEY_RECRUITMENT",
}
HARD_FACTS = ("ARITHMETIC_MISMATCH", "REUSED_SCREENSHOT", "REGULATOR_WARNING")

RETURN_RX = re.compile(
    r"(\d{1,4}(?:[.,]\d+)?)\s?%\s?(?:(?:per|a|an|each|every|this|in a|in one|/|na|w|w tym|w ci\u0105gu)\s?)?"
    r"(month|monthly|mo|miesi\u0105c|miesi\u0119cznie|mies|week|weekly|tydzie\u0144|tygodniowo|day|daily|dzie\u0144|dziennie)\b", re.I)
RISK_RX = re.compile(r"risk|ryzyk|not financial advice|nie jest porad\u0105|past performance|you (?:may|can|could) lose|losses|strat", re.I)
TIMEFRAME_RX = re.compile(r"drawdown|obsuni\u0119ci|period|okres|since \d{4}|od \d{4}|over \d+ (?:months|years|trades)|fees|prowizj|\d+ trades|transakcj", re.I)
RECORD_RX = re.compile(r"broker statement|platform statement|verified track record|independently verified|audited|"
                       r"tax (?:return|filing)|business filing|third[- ]party verif|wyci\u0105g|zeznanie podatkowe|zweryfikowan", re.I)
STATEMENT_RX = re.compile(r"(?:[$\u20ac\u00a3]\s?\d|\d[\d ,.]*\s?(?:z\u0142|pln|usd|eur)\b).*?\b(?:made|make|earn|earned|earning|revenue|sales|profit|income|zarabia|zarobi|przych|zysk)|"
                          r"\b(?:made|make|earn|earned|earning|revenue|sales|profit|income|zarabia|zarobi|przych|zysk)\w*\b.*?(?:[$\u20ac\u00a3]\s?\d|\d\s?(?:z\u0142|pln|usd|eur)\b)", re.I)
SENTENCE_RX = re.compile(r"(?<=[.!?])\s+|\n+")
CATEGORY_RX = (
    ("student_results", re.compile(r"\bstudents?\b|\bclients?\b|\bmembers?\b|kursant|uczni|klien", re.I)),
    ("revenue", re.compile(r"revenue|in sales|gross|turnover|sold \$|przych", re.I)),
    ("profit", re.compile(r"profit|net\b|take[- ]home|after (?:costs|expenses)|zysk|na czysto", re.I)),
    ("lifestyle", re.compile(r"lambo|ferrari|rolex|villa|yacht|beach|travel the world|laptop lifestyle|financial freedom|wolno\u015b\u0107 finansowa|podr\u00f3\u017c", re.I)),
)


def pack_path() -> Path:
    """rules/ next to this module; after 'pip install .' the data files are under <prefix>/share/<repo prefix>/rules."""
    local = HERE / "rules" / PACK_NAME
    if local.is_file():
        return local
    return Path(sys.prefix) / "share" / __name__.partition("_")[0] / "rules" / PACK_NAME


def pack_sha256(path: Path | None = None) -> str:
    return hashlib.sha256((path or pack_path()).read_bytes()).hexdigest()


_CACHE: dict = {}


def load_pack(path: Path | None = None) -> dict:
    p = path or pack_path()
    key = str(p)
    if key not in _CACHE:
        pack = json.loads(p.read_text(encoding="utf-8"))
        if pack.get("schema") != "bf.rulepack/1" or pack.get("name") != "money-claims" or pack.get("version") != PACK_VERSION:
            raise ValueError("money-claims pack: unexpected schema, name or version")
        pack["_compiled"] = [(pt, re.compile(pt["regex"], re.I if "i" in (pt.get("flags") or "") else 0)) for pt in pack["patterns"]]
        _CACHE[key] = pack
    return _CACHE[key]


def scan(text: str, pack: dict | None = None) -> list:
    pack = pack or load_pack()
    hits = []
    for pt, rx in pack["_compiled"]:
        for m in rx.finditer(text or ""):
            hits.append({"id": pt["id"], "category": pt["category"], "weight": pt["weight"],
                         "match": m.group(0)[:80], "start": m.start()})
    return hits


def _combine(weights) -> float:
    keep = 1.0
    for w in weights:
        keep *= 1.0 - float(w)
    return 1.0 - keep


def returns(text: str) -> list:
    out = []
    for m in RETURN_RX.finditer(text or ""):
        val = float(m.group(1).replace(",", "."))
        unit = m.group(2).lower()
        if unit.startswith(("week", "tydz", "tyg")):
            monthly = val * WEEKS_PER_MONTH
        elif unit.startswith(("day", "dai", "dzie", "dzie\u0144")):
            monthly = val * DAYS_PER_MONTH
        else:
            monthly = val
        r = round(monthly / 100.0, 4)
        th = load_pack()["thresholds"]
        kind = conf = None
        if r > th["monthly_return_extreme"]:
            kind, conf = "MONEY_RETURN_EXTREME", 0.80
        elif r > th["monthly_return_implausible"]:
            kind, conf = "MONEY_RETURN_IMPLAUSIBLE", 0.60
        out.append({"match": m.group(0), "start": m.start(), "monthly_return": r, "flag": kind, "confidence": conf})
    return out


def absence(text: str, categories: set, rets: list) -> list:
    flags = []
    if categories & {"trading_signals", "guarantee", "gain_proof"} and not RISK_RX.search(text or ""):
        flags.append("NO_RISK_DISCLOSURE")
    if ("gain_proof" in categories or any(r["flag"] for r in rets)) and not TIMEFRAME_RX.search(text or ""):
        flags.append("NO_TIMEFRAME_OR_DRAWDOWN")
    if categories & {"income_claim", "gain_proof"} and not RECORD_RX.search(text or ""):
        flags.append("NO_THIRD_PARTY_RECORD")
    return flags


def analyze(text: str, hard_facts=(), location: str = "text", pack: dict | None = None) -> dict:
    """The pack applied to one text. hard_facts: names from HARD_FACTS that the caller has established with evidence."""
    pack = pack or load_pack()
    hits = scan(text, pack)
    order = [pt["id"] for pt in pack["patterns"]]
    ids = sorted({h["id"] for h in hits}, key=order.index)
    weight = {pt["id"]: pt["weight"] for pt in pack["patterns"]}
    cat_of = {pt["id"]: pt["category"] for pt in pack["patterns"]}
    cats_order = []
    for i in ids:
        if cat_of[i] not in cats_order:
            cats_order.append(cat_of[i])
    raw = _combine(weight[i] for i in ids)
    cap = SINGLE_CATEGORY_CAP if len(cats_order) <= 1 else MULTI_CATEGORY_CAP
    hard = [h for h in hard_facts or () if h in HARD_FACTS]
    conf = max(HARD_FACT_FLOOR, min(raw, HARD_FACT_CAP)) if hard else (min(raw, cap) if ids else 0.0)
    rets = returns(text)
    flags = absence(text, set(cats_order), rets)
    signals = []
    for cat in cats_order:
        cids = [i for i in ids if cat_of[i] == cat]
        c = round(min(SINGLE_CATEGORY_CAP, _combine(weight[i] for i in cids)), 2)
        ev = [f"{location}@{h['start']}: {h['id']} matched '{h['match']}'" for h in hits if h["category"] == cat][:5]
        signals.append({"kind": CATEGORY_SIGNAL[cat], "confidence": c, "modality": None, "evidence": ev,
                        "note": "pattern hit of the shared money-claims pack: a lead, not a verdict"})
    for r in rets:
        if r["flag"]:
            signals.append({"kind": r["flag"], "confidence": r["confidence"], "modality": None,
                            "evidence": [f"{location}@{r['start']}: '{r['match']}' = {r['monthly_return']:.0%} a month"],
                            "note": "the claim is flagged, not the person"})
    if "NO_THIRD_PARTY_RECORD" in flags:
        signals.append({"kind": "MONEY_UNVERIFIABLE", "confidence": UNVERIFIABLE_CONF, "modality": None,
                        "evidence": [f"{location}: income or gain claim with no broker statement, filing or verified record offered"],
                        "note": "absence flag NO_THIRD_PARTY_RECORD"})
    return {"pack": {"name": pack["name"], "version": pack["version"]}, "ids": ids, "categories": cats_order,
            "hits": hits, "raw": round(raw, 4), "cap": cap, "confidence": round(conf, 2), "hard_facts": hard,
            "returns": rets, "absence": flags, "signals": signals,
            "verifiability_ladder": list(pack["verifiability_ladder"]), "regulator_leads": pack["regulator_leads"],
            "not_advice": "Evidence and leads, never financial advice."}


def golden(text: str, hard_facts=()) -> dict:
    """The fields the golden vectors compare (the same in SMBF, FNBF and GBF)."""
    a = analyze(text, hard_facts)
    return {"ids": a["ids"], "categories": a["categories"], "confidence": a["confidence"], "absence": a["absence"],
            "returns": [r["flag"] for r in a["returns"] if r["flag"]]}


def classify(sentence: str) -> str:
    for cat, rx in CATEGORY_RX:
        if rx.search(sentence):
            return cat
    return "income"


def draft_promises(text: str, location: str = "text", start_id: int = 1) -> list:
    """Draft FACT promises for every earnings, revenue, student-result or return statement (researched: false)."""
    out, n, pos = [], start_id, 0
    for raw in SENTENCE_RX.split(text or ""):
        s = raw.strip()
        here = (text or "").find(raw, pos)
        pos = here + len(raw) if here >= 0 else pos
        if not s:
            continue
        hit = [h for h in scan(s) if h["category"] in ("income_claim", "gain_proof", "guarantee", "trading_signals")]
        strong = any(h["id"] in ("INCOME_FIGURE", "GAIN_SCREENSHOT_WORDS", "GUARANTEED") for h in hit)
        if not strong and not RETURN_RX.search(s) and not STATEMENT_RX.search(s):
            continue
        cat = classify(s)
        out.append({"id": f"P{n}", "text": s[:400], "location": f"{location}@{max(here, 0)}", "claim_type": "FACT",
                    "category": cat, "part": "income", "centrality": 2, "verdict": "UNVERIFIABLE", "confidence": "LOW",
                    "researched": False, "proof_offered": None, "proof_checked": None, "evidence": [], "searched": [],
                    "manipulation": [], "rationale": ""})
        n += 1
    return out
