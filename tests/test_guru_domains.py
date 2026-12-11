import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import fnbf_guru_domains as D
from helpers import load


def test_collect_roles_and_export():
    doms = D.collect(["Buy at https://pay.example.com/checkout?x=1 and see https://www.course.example.com/"],
                     ["https://tools.example.net/list?ref=vex7"])
    assert [(d["domain"], d["roles"]) for d in doms] == [("course.example.com", ["page"]), ("pay.example.com", ["checkout"]), ("tools.example.net", ["affiliate"])]
    bl = [{"type": "domain", "value": "course.example.com", "reason": "P1 MISLEADING"}, {"type": "account", "value": "@fictional_coach", "reason": "same funnel"}]
    doms_out = D.export(bl, "domains").splitlines()
    assert doms_out[1:] == ["course.example.com"] and "one domain per line" in doms_out[0] and "||course.example.com^" in D.export(bl, "ublock")
    txt = D.export(bl)
    assert "account\t@fictional_coach" in txt and "nothing was reported or blocked" in txt
    assert D.handles(["follow @fictional_coach and @fictional_coach"]) == ["fictional_coach"]


GBF_SCRIPTS = Path(os.environ.get("GBF_SCRIPTS_DIR") or "no-gbf-checkout")  # set it to the scripts folder of a GBF checkout to compare live


def test_export_is_the_same_as_the_gbf_export_on_the_stored_fixture():
    """The export format of the Guru Bullshit Firewall is kept byte for byte (headers still say GBF), so its files stay compatible."""
    gold = load("domains_export_gbf.v1.json")
    for fmt, want in gold["formats"].items():
        assert D.export(gold["block_list"], fmt) == want, fmt
    for fmt, want in gold["empty_formats"].items():
        assert D.export([], fmt) == want, fmt
    assert D.collect(gold["collect"]["texts"], gold["collect"]["links"]) == gold["collect"]["result"]
    assert D.handles(gold["handles_in"]) == gold["handles"]
    domains = gold["formats"]["domains"].splitlines()
    assert domains[0] == "# GBF local block list: one domain per line" and domains[1:] == sorted(set(domains[1:]))
    assert gold["formats"]["ublock"].splitlines()[0] == "! GBF local block list (uBlock filters); import it yourself"
    assert gold["formats"]["txt"].splitlines()[0] == "# GBF local block list: evidence in the report; nothing was reported or blocked on any platform"
    assert "account\t@fictional_coach" in gold["formats"]["txt"] and "@fictional_coach" not in gold["formats"]["domains"]


@pytest.mark.skipif(not GBF_SCRIPTS.is_dir(), reason="set GBF_SCRIPTS_DIR to the scripts folder of a GBF checkout to compare live")
def test_export_matches_the_live_gbf_module_when_it_is_here():
    code = ("import sys, json; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); import gbf_domains as D; "
            "bl = json.loads(sys.argv[2]); print(json.dumps({f: D.export(bl, f) for f in ('txt', 'domains', 'ublock')}))")
    gold = load("domains_export_gbf.v1.json")
    out = subprocess.run([sys.executable, "-B", "-c", code, str(GBF_SCRIPTS), json.dumps(gold["block_list"])], capture_output=True, text=True,
                         timeout=60, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert out.returncode == 0, out.stderr[:300]
    live = json.loads(out.stdout)
    for fmt in ("txt", "domains", "ublock"):
        assert live[fmt] == D.export(gold["block_list"], fmt), fmt


def _domains_of(values):
    return D.export([{"type": "domain", "value": v, "reason": "x"} for v in values], "domains").splitlines()[1:]


def test_the_domains_export_holds_only_valid_public_domain_names():
    bad = ["127.0.0.1", "10.0.0.1", "::1", "2001:db8::1", "[::1]", "2130706433", "example..com", ".example.com", "example.com.", "foo_bar", "foo_bar.example.com",
           "localhost", "-bad.example.com", "bad-.example.com", "a" * 64 + ".example.com", "exa mple.com", "exa$mple.com", "example.123", "", "  "]
    assert _domains_of(bad) == []
    assert _domains_of(bad + ["valid-domain.example", "a" * 63 + ".example.com"]) == sorted(["valid-domain.example", "a" * 63 + ".example.com"])


def test_the_domains_export_lower_cases_converts_idna_and_lists_a_name_once():
    assert _domains_of(["Example.COM", "example.com", " example.com "]) == ["example.com"]
    assert _domains_of(["B\u00fccher.Example", "xn--bcher-kva.example"]) == ["xn--bcher-kva.example"]
    assert _domains_of(["x" * 63 + ".a-b.example", "1-2.example", "xn--bcher-kva.example"]) == sorted(["x" * 63 + ".a-b.example", "1-2.example", "xn--bcher-kva.example"])


def test_the_domains_export_does_not_change_the_other_formats():
    bl = [{"type": "domain", "value": "127.0.0.1", "reason": "r"}, {"type": "domain", "value": "course.example.com", "reason": "r"}]
    assert "||127.0.0.1^" in D.export(bl, "ublock") and "domain\t127.0.0.1\tr" in D.export(bl, "txt")
    assert D.export(bl, "domains") == "# GBF local block list: one domain per line\ncourse.example.com\n"


def test_a_block_list_built_from_a_funnel_never_holds_a_platform_or_an_account():
    doms = D.collect(["see https://www.instagram.com/coach and https://pay.example.com/checkout and https://bit.ly/x"], ["https://www.course.example.com/"])
    bl = D.block_list(doms)
    assert [b["value"] for b in bl] == ["course.example.com", "pay.example.com"]
    assert all(b["type"] == "domain" for b in bl) and "checkout" in bl[1]["reason"]
