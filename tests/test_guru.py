"""The guru module as a whole: the result format, stable ids, dedup, no input, no network or form code in the sources."""
import hashlib
import re
from pathlib import Path

import fnbf_guru as G
from helpers import load

HERE = Path(G.__file__).resolve().parent
PAGE = ("I make $10,000/month with AI. Make 5% a day guaranteed, risk-free. Only 3 spots left! "
        "Follow @fictional_coach. Buy at https://pay.example.com/checkout?ref=vex7 or see https://www.course.example.com/")
ITEMS = [{"id": "L1", "location": "lesson.txt:1", "kind": "text",
          "text": "a good prompt states the task, gives the context, shows an example of the output and says what to avoid"}]
SOURCES = [{"url": "https://docs.example.org/guide", "title": "Free guide (fictional)", "accessed": "2026-12-10",
            "text": "A good prompt states the task, gives the context, shows an example of the output and says what to avoid."}]


def test_the_result_has_the_family_module_format():
    res = G.run({"text": PAGE, "location": "post", "content_items": ITEMS, "content_sources": SOURCES})
    assert set(res) == {"module", "status", "signals", "leads", "limits", "data"}
    assert res["module"] == "guru" and res["status"] in G.STATUSES
    assert res["signals"]
    for s in res["signals"]:
        assert set(s) == {"id", "kind", "confidence", "modality", "evidence", "note"}
        assert 0.0 <= s["confidence"] <= 1.0 and s["evidence"] and s["modality"] in (None, "text", "media")
    for lead in res["leads"]:
        assert set(lead) == {"label", "url_or_plan", "manual"} and lead["manual"] is True
    assert "never financial advice" in res["data"]["not_advice"]
    assert {s["kind"] for s in res["signals"]} >= {"MONEY_INCOME_CLAIM", "RECYCLED_CONTENT"}


def test_ids_are_stable_and_unique_and_hash_the_kind_and_the_evidence():
    a = G.run({"text": PAGE})
    b = G.run({"text": PAGE})
    assert [s["id"] for s in a["signals"]] == [s["id"] for s in b["signals"]]
    assert len({s["id"] for s in a["signals"]}) == len(a["signals"])
    s = a["signals"][0]
    want = hashlib.sha256((s["kind"] + "\x1f" + "\x1e".join(s["evidence"])).encode("utf-8")).hexdigest()[:16]
    assert s["id"] == want == G.signal_id(s["kind"], s["evidence"])


def test_no_input_is_reported_not_guessed():
    for empty in (None, {}, {"text": ""}, {"pages": []}):
        res = G.run(empty)
        assert res["status"] == "NO_INPUT" and res["signals"] == [] and res["limits"]


def test_the_domains_of_the_funnel_and_the_blocklist_export():
    res = G.run({"text": PAGE, "location": "post"})
    names = [d["domain"] for d in res["data"]["domains"]]
    assert "pay.example.com" in names and "course.example.com" in names
    out = G.blocklist(res, "domains").splitlines()
    assert out[0] == "# GBF local block list: one domain per line" and out[1:] == sorted(set(out[1:]))
    assert res["data"]["handles"] == ["fictional_coach"]
    assert "@fictional_coach" not in G.blocklist(res, "txt")


def test_the_domains_export_of_a_funnel_with_odd_hosts_holds_only_domain_names():
    text = "Buy at http://127.0.0.1/pay and http://[::1]/x and http://example..com/y and http://foo_bar/z and https://valid-domain.example/ and @fictional_coach"
    res = G.run({"text": text, "location": "post"})
    assert G.blocklist(res, "domains").splitlines()[1:] == ["valid-domain.example"]


def test_a_funnel_stops_at_a_form_and_never_submits_it():
    html = '<p>Join now</p><form action="https://pay.example.com/c" method="post"><input name="email" type="email"></form>'
    res = G.run({"pages": [{"url": "https://course.example.com/", "html": html}, {"url": "https://course.example.com/next", "html": "<p>x</p>"}]})
    assert len(res["data"]["funnel"]["steps"]) == 1
    assert res["data"]["funnel"]["forms"][0]["submitted"] is False
    assert "no form is ever submitted" in res["data"]["funnel"]["end_of_map"]


def test_the_sources_have_no_network_form_login_or_process_code():
    forbidden = [r"urlopen", r"build_opener", r"http\.client", r"requests\.", r"httpx", r"socket\.", r"smtplib", r"subprocess", r"os\.system",
                 r"method\s*=\s*['\"]POST['\"]", r"\.post\(", r"urlencode\(", r"selenium", r"playwright", r"\.submit\(", r"\.click\(", r"cookiejar",
                 r"\blogin\(", r"\bsign_?up\("]
    hits = []
    for p in sorted(HERE.glob("fnbf_guru*.py")):
        src = p.read_text(encoding="utf-8")
        for rx in forbidden:
            for m in re.finditer(rx, src):
                hits.append((p.name, src[:m.start()].count("\n") + 1, rx))
    assert hits == []


def test_the_sources_do_not_import_the_host_repositories():
    own = G.__name__.partition("_")[0]  # bf in the source, smbf or fnbf in a copy: a module may import its own family only
    others = "|".join(sorted({"smbf", "fnbf", "gbf", "aibf", "bf"} - {own}))
    for p in sorted(HERE.glob(own + "_guru*.py")):
        assert not re.search(r"^\s*(import|from)\s+(" + others + r")_\w*", p.read_text(encoding="utf-8"), re.M), p.name


def test_the_three_rule_packs_load_and_the_money_pack_is_the_shared_one():
    import fnbf_guru_funnel
    import fnbf_guru_money
    import fnbf_guru_testimonials
    assert fnbf_guru_funnel.load_rules()["name"] == "funnel" and fnbf_guru_testimonials.load_rules()["name"] == "testimonials"
    assert fnbf_guru_money.pack_sha256() == fnbf_guru_money.PACK_SHA256
    assert load("money_golden.v1.json")["pack_sha256"] == fnbf_guru_money.PACK_SHA256
