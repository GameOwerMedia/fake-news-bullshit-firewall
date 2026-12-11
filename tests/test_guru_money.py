import hashlib
import json
import re

import fnbf_guru_money as M
from helpers import load

def test_pack_is_the_verbatim_shared_copy():
    pack_file = M.pack_path()
    sha = hashlib.sha256(pack_file.read_bytes()).hexdigest()
    assert sha == M.PACK_SHA256 == M.pack_sha256() == load("money_golden.v1.json")["pack_sha256"]
    pack = json.loads(pack_file.read_text(encoding="utf-8"))
    assert pack["name"] == "money-claims" and pack["version"] == M.PACK_VERSION == 1


def test_golden_vectors():
    gold = load("money_golden.v1.json")
    assert gold["pack"] == "money-claims" and gold["pack_version"] == 1 and len(gold["vectors"]) >= 10
    for v in gold["vectors"]:
        assert M.golden(v["text"], v["hard_facts"]) == v["expect"], v["name"]


def test_caps_from_the_pack_note():
    one = M.analyze("Make $10k per month. Passive income, financial freedom, quit your job!")
    assert one["categories"] == ["income_claim"] and one["confidence"] == 0.40
    two = M.analyze("Guaranteed income of $9,000 a month, risk-free. Only 3 spots left!")
    assert len(two["categories"]) >= 2 and two["confidence"] <= 0.70
    hard = M.analyze("Profit today +500%", hard_facts=["ARITHMETIC_MISMATCH"])
    assert hard["confidence"] >= 0.85
    assert M.analyze("Profit today +500%", hard_facts=["I_SAY_SO"])["confidence"] < 0.85


def test_honest_educational_text_stays_quiet():
    a = M.analyze("A beginner course in spreadsheet bookkeeping. We promise no income; results vary and there is risk.")
    assert a["ids"] == [] and a["signals"] == [] and a["confidence"] == 0


def test_returns_and_absence_flags():
    a = M.analyze("Copy my trades: 12% per month, 2% daily.")
    assert [r["flag"] for r in a["returns"]] == ["MONEY_RETURN_IMPLAUSIBLE", "MONEY_RETURN_EXTREME"]
    assert "NO_RISK_DISCLOSURE" in a["absence"]
    kinds = {s["kind"] for s in a["signals"]}
    assert {"MONEY_SIGNAL_SELLING", "MONEY_RETURN_EXTREME"} <= kinds
    assert all(s["evidence"] and 0 <= s["confidence"] <= 1 for s in a["signals"])
    assert "never financial advice" in a["not_advice"]


def test_draft_promises_are_unresearched_facts():
    ps = M.draft_promises("Welcome! My students made $250,000 in sales last quarter. I earn $10k a month. Join today.", "page")
    assert [p["category"] for p in ps] == ["student_results", "income"]
    assert all(p["researched"] is False and p["claim_type"] == "FACT" and p["part"] == "income" for p in ps)
    assert re.match(r"page@\d+", ps[0]["location"])
