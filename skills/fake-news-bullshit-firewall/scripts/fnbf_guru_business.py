"""fnbf_guru_business - business-model leads: selling the dream, recruitment structure, affiliate links behind "free" resources.

Input: the coach's public bio or profile text, the product list the agent saw, and links from the pages. Uses the shared
money-claims pack for recruitment and affiliate patterns. Regulator warning lists and consumer-protection notices are
MANUAL leads: the module names where to look, the agent looks by hand and records the date; nothing is queried automatically.
It never accuses a person: it reports patterns with evidence.
"""
from __future__ import annotations

import re

import fnbf_guru_money

PRODUCT_RX = re.compile(r"\b(course|masterclass|mentorship|coaching|program(?:me)?|academy|bootcamp|blueprint|mastermind|kurs|szkolenie|mentoring)\b", re.I)
MONEY_TOPIC_RX = re.compile(r"make money|making money|income|profit|wealth|side hustle|passive|cash ?flow|six figures|7[- ]figure|\$\d+k|financial freedom|zarabia|doch\u00f3d|zysk", re.I)
FREE_RX = re.compile(r"\bfree\b|darmow|gratis|bezp\u0142atn", re.I)
CONF = {"SELLS_THE_DREAM_SOME": 0.4, "SELLS_THE_DREAM_ALL": 0.6, "RECRUITMENT_ONE": 0.4, "RECRUITMENT_MANY": 0.6, "AFFILIATE_FREE_RESOURCE": 0.4}
REGULATOR_LEADS = [
    {"kind": "regulator_warning_list", "where": "the national financial regulator's warning list in the coach's country (for example FCA, SEC, KNF)", "looked_up": None},
    {"kind": "regulator_warning_list", "where": "ESMA and national regulators' notices about unauthorised investment advice", "looked_up": None},
    {"kind": "consumer_protection", "where": "the consumer-protection office's notices and decisions (for example FTC, UOKiK)", "looked_up": None},
    {"kind": "public_complaints", "where": "public complaint and review boards, with dates, not anonymous rumours", "looked_up": None},
]


def analyze(bio: str = "", products: list | None = None, links: list | None = None) -> dict:
    signals = []
    prods = [p for p in (products or []) if isinstance(p, str) and p.strip()]
    if not prods and bio:
        prods = [s.strip() for s in re.split(r"[.\n;|]", bio) if PRODUCT_RX.search(s)]
    money_prods = [p for p in prods if PRODUCT_RX.search(p) and MONEY_TOPIC_RX.search(p)]
    if money_prods:
        allm = len(money_prods) == len(prods) and len(prods) >= 2
        signals.append({"kind": "SELLS_THE_DREAM", "confidence": CONF["SELLS_THE_DREAM_ALL" if allm else "SELLS_THE_DREAM_SOME"], "modality": None,
                        "evidence": [f"{len(money_prods)} of {len(prods)} products are courses or coaching about making money: " + "; ".join(p[:60] for p in money_prods[:3])],
                        "note": "the income may come from selling the course, not from the method taught"})
    rec = [h for h in fnbf_guru_money.scan(bio) if h["category"] == "pyramid"]
    if rec:
        signals.append({"kind": "MONEY_RECRUITMENT", "confidence": CONF["RECRUITMENT_MANY" if len(rec) >= 2 else "RECRUITMENT_ONE"], "modality": None,
                        "evidence": [f"bio@{h['start']}: '{h['match']}'" for h in rec[:4]], "note": "recruitment and rank language (MLM pattern): a lead"})
    aff = []
    for l in links or []:
        url, label = (l.get("url"), l.get("label", "")) if isinstance(l, dict) else (str(l), "")
        if FREE_RX.search(label + " " + url) and re.search(r"[?&](?:ref|aff|affiliate|referral|subid|utm_campaign)=", url or "", re.I):
            aff.append(f"'{label[:40]}' -> {url[:120]}")
    if aff:
        signals.append({"kind": "AFFILIATE_FREE_RESOURCE", "confidence": CONF["AFFILIATE_FREE_RESOURCE"], "modality": None, "evidence": aff[:5],
                        "note": "a 'free' resource that pays the coach a commission"})
    return {"products": prods, "money_products": money_prods, "signals": signals, "leads": [dict(x) for x in REGULATOR_LEADS],
            "limits": ["regulator lists and complaints are manual leads: record the date you looked"]}
