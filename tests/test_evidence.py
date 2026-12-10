"""Evidence layer, IFCN snapshot, cross-examination and opt-in attribution. All offline: fake network, fake runner."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import fixtures as X
import fnbf_crossexam as CX
import fnbf_evidence as E
import fnbf_ifcn as I
import fnbf_integrations as FI
import fnbf_render as R
import fnbf_schema as S
from fnbf_fetch import FetchError

KEY = "test-key-not-real-123"


def jresp(obj, status=200, url="https://api.example.org/x"):
    return X.resp(status=status, body=json.dumps(obj), ctype="application/json", url=url)


def report_with(*claims, lang="en"):
    rep = S.new_report("Test", "https://news.example.com/a")
    rep["subject"]["language"] = lang
    rep["claims"] = list(claims)
    return rep


def fact(cid, text, cent=3, entities=()):
    c = S.new_claim(cid, text, "FACT")
    c["centrality"] = cent
    c["extraction"] = {"checkable": {"entities": list(entities)}}
    return c


def quote(cid, text, q, speaker):
    c = S.new_claim(cid, text, "QUOTE")
    c["quote"], c["attribution"] = q, {"speaker": speaker, "verb": "said", "resolved": True, "status": ""}
    c["centrality"] = 3
    return c


class Router:
    """Fake http_get routing by URL prefix."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, timeout=25, max_bytes=3_000_000):
        self.calls.append(url)
        for prefix, r in self.routes.items():
            if url.startswith(prefix):
                if isinstance(r, Exception):
                    raise r
                return r
        raise FetchError("no route: " + url)


GFC = {"claims": [{"text": "72 killed in Brindlemoor", "claimant": "Social media", "claimReview": [
    {"publisher": {"name": "Example Fact Check", "site": "factcheck.example.org"}, "url": "https://factcheck.example.org/doc.123",
     "title": "Yes, the flood killed 72", "reviewDate": "2026-11-05T10:00:00Z", "textualRating": "True"}]}]}
WIKI = {"pages": [{"key": "Brindlemoor", "title": "Brindlemoor", "excerpt": "a <span class=\"searchmatch\">village</span>", "description": "fictional village (test data)"}]}
WD = {"search": [{"id": "Q9990001", "label": "Jan Przykładowy", "description": "fictional politician (test data)"}]}
GDELT = {"articles": [{"url": "https://news.example.org/story", "title": "Flood kills 72", "domain": "news.example.org", "seendate": "20261103T101500Z"},
                      {"url": "https://www.news.example.org/story?utm_source=x", "title": "Flood kills 72 (copy)", "domain": "news.example.org", "seendate": "20261103T111500Z"}]}
OA = {"results": [{"display_name": "Microplastics in the human brain", "doi": "https://doi.org/10.1/abc", "publication_date": "2024-09-16",
                   "primary_location": {"source": {"display_name": "JAMA Network Open"}}}]}
CR = {"message": {"items": [{"title": ["Microplastics paper"], "URL": "https://doi.org/10.2/xyz", "issued": {"date-parts": [(2023, 2, 14)]},
                             "container-title": ["Some Journal"], "type": "journal-article"}]}}
ES = {"label": "Unemployment by sex and age - monthly data", "updated": "2026-12-02T11:00:00+0100", "value": {"0": 3.2},
      "dimension": {"time": {"category": {"label": {"2026-10": "2026-10"}}}}}
ISAP = {"count": 2, "items": [{"address": "WDU20180001000", "title": "Ustawa z dnia 10 maja 2018 r. o ochronie danych osobowych",
                               "displayAddress": "Dz.U. 2018 poz. 1000", "promulgation": "2018-05-24", "status": "obowiązujący"},
                              {"address": "WDU20180000001", "title": "Rozporządzenie w sprawie czegoś zupełnie innego", "displayAddress": "Dz.U. 2018 poz. 1"}]}

ALL = {
    "https://factchecktools.googleapis.com/": jresp(GFC), "https://en.wikipedia.org/": jresp(WIKI), "https://pl.wikipedia.org/": jresp(WIKI),
    "https://www.wikidata.org/": jresp(WD), "https://api.gdeltproject.org/": jresp(GDELT), "https://api.openalex.org/": jresp(OA),
    "https://api.crossref.org/": jresp(CR), "https://ec.europa.eu/eurostat/": jresp(ES), "https://api.sejm.gov.pl/": jresp(ISAP),
}
NOSLEEP = lambda s: None  # noqa: E731


class ProviderStatusTests(unittest.TestCase):
    def test_keys_and_selection(self):
        rows = {r["name"]: r for r in E.provider_status({})}
        self.assertFalse(rows["google_factcheck"]["configured"])
        self.assertEqual(rows["google_factcheck"]["needs"], "FNBF_GOOGLE_FACTCHECK_KEY")
        for n in ("openalex", "crossref", "wikipedia", "wikidata", "eurostat", "isap", "gdelt"):
            self.assertTrue(rows[n]["enabled"] and rows[n]["needs"] is None, n)
        rows = {r["name"]: r for r in E.provider_status({"FNBF_PROVIDERS": "wikipedia, gdelt"})}
        self.assertEqual({n for n, r in rows.items() if r["enabled"]}, {"wikipedia", "gdelt"})

    def test_no_key_in_repo(self):
        root = Path(__file__).resolve().parent.parent
        for p in root.rglob("*.py"):
            self.assertNotRegex(p.read_text(encoding="utf-8"), r"AIza[0-9A-Za-z_-]{20,}", p.name)


class EvidenceRunTests(unittest.TestCase):
    def run_ev(self, rep, env=None, routes=None, **kw):
        net = Router(routes if routes is not None else ALL)
        log = E.run_evidence(rep, http_get=net, env=env or {}, sleep=NOSLEEP, **kw)
        return log, net

    def test_without_key_google_is_not_configured_and_never_called(self):
        rep = report_with(fact("C1", "A flood killed 72 people in Brindlemoor on 2 November 2026.", entities=["Brindlemoor"]))
        log, net = self.run_ev(rep)
        self.assertEqual(log["providers"]["google_factcheck"], "not configured (FNBF_GOOGLE_FACTCHECK_KEY)")
        self.assertFalse(any("factchecktools" in u for u in net.calls))
        c = rep["claims"][0]
        self.assertTrue(c["leads"])
        self.assertEqual(c["verdict"], "UNCHECKED", "leads never change a verdict")
        self.assertEqual(c["evidence"], [])
        self.assertEqual(S.validate(rep), [])

    def test_claimreview_with_key_ifcn_and_redaction(self):
        rep = report_with(fact("C1", "A flood killed 72 people in Brindlemoor on 2 November 2026.", entities=["Brindlemoor"]))
        snap = {"retrieved": "2026-12-09", "signatories": [{"name": "Example Fact Check", "domain": "factcheck.example.org", "status": "Verified Signatory", "expired": False}]}
        log, net = self.run_ev(rep, env={"FNBF_GOOGLE_FACTCHECK_KEY": KEY}, ifcn=snap)
        c = rep["claims"][0]
        cr = [x for x in c["leads"] if x["kind"] == "claimreview"]
        self.assertEqual(len(cr), 1)
        self.assertEqual((cr[0]["rating"], cr[0]["ifcn_signatory"], cr[0]["source_type"]), ("True", "yes", "FACT_CHECK"))
        self.assertEqual(log["with_claimreview"], 1)
        self.assertNotIn(KEY, json.dumps(rep))
        self.assertTrue(any(KEY in u for u in net.calls), "the key is sent to the API only")

    def test_key_never_in_errors(self):
        rep = report_with(fact("C1", "A flood killed 72 people in Brindlemoor.", entities=["Brindlemoor"]))
        routes = dict(ALL, **{"https://factchecktools.googleapis.com/": FetchError("boom key=" + KEY)})
        self.run_ev(rep, env={"FNBF_GOOGLE_FACTCHECK_KEY": KEY})
        log, _ = self.run_ev(rep, env={"FNBF_GOOGLE_FACTCHECK_KEY": KEY}, routes=routes)
        self.assertNotIn(KEY, json.dumps(rep))
        self.assertIn("google_factcheck", rep["claims"][0]["lead_summary"]["errors"])

    def test_dedupe_cluster_and_primary_first(self):
        rep = report_with(fact("C1", "A new study by researchers found microplastics in the human brain in 2024.", entities=["A"]))
        self.run_ev(rep)
        leads = rep["claims"][0]["leads"]
        urls = [x["url"] for x in leads]
        self.assertEqual(sum("news.example.org/story" in u for u in urls), 1, "tracking-parameter copy dropped")
        self.assertEqual(leads[0]["source_type"], "PRIMARY")
        ranks = [E.SOURCE_RANK[x["source_type"]] for x in leads]
        self.assertEqual(ranks, sorted(ranks))
        self.assertTrue(all(x.get("origin") for x in leads))
        self.assertGreaterEqual(rep["claims"][0]["lead_summary"]["primary"], 2)

    def test_rate_limit_stops_provider(self):
        rep = report_with(fact("C1", "A flood killed 72 people in Brindlemoor.", entities=["Brindlemoor"]),
                          fact("C2", "Officials in Fictovia said 40 people were hurt in Brindlemoor.", entities=["Fictovia"]))
        routes = dict(ALL, **{"https://api.gdeltproject.org/": jresp({}, status=429)})
        slept = []
        net = Router(routes)
        log = E.run_evidence(rep, http_get=net, env={}, sleep=slept.append)
        self.assertTrue(log["providers"]["gdelt"].startswith("stopped"))
        self.assertIn("after one backoff", log["providers"]["gdelt"])
        self.assertEqual(sum("gdeltproject" in u for u in net.calls), 2, "one retry after the backoff, then off")
        self.assertIn(30.0, slept)
        X429 = X.resp(status=429, body="", headers={"retry-after": "7"})
        net = Router(dict(ALL, **{"https://api.gdeltproject.org/": X429}))
        slept = []
        E.run_evidence(report_with(fact("C1", "A flood killed 72 people in Brindlemoor.", entities=["Brindlemoor"])), http_get=net, env={"FNBF_PROVIDERS": "gdelt"}, sleep=slept.append)
        self.assertIn(7.0, slept)

    def test_rejection_page_is_an_error_not_a_crash(self):
        rep = report_with(fact("C1", "Ustawa o ochronie danych osobowych z 2018 roku wprowadziła kary.", entities=[]), lang="pl")
        routes = dict(ALL, **{"https://api.sejm.gov.pl/": X.resp(body="<html><title>Request Rejected</title></html>")})
        self.run_ev(rep, routes=routes)
        self.assertIn("not a JSON answer", rep["claims"][0]["lead_summary"]["errors"]["isap"])

    def test_isap_eurostat_wikidata_applicability(self):
        law = fact("C1", "Ustawa o ochronie danych osobowych z 2018 roku wprowadziła nowe kary.")
        stat = fact("C2", "Unemployment in Poland fell to 3.2% in October.", entities=["Poland"])
        q = quote("C3", 'Jan Przykładowy said "there will be no tax rises in 2026".', "there will be no tax rises in 2026", "Jan Przykładowy")
        rep = report_with(law, stat, q, lang="pl")
        self.run_ev(rep)
        self.assertEqual([x["title"][:23] for x in law["leads"] if x["provider"] == "isap"], ["Ustawa z dnia 10 maja 2"])
        es = [x for x in stat["leads"] if x["provider"] == "eurostat"]
        self.assertEqual(len(es), 1)
        self.assertIn("(PL)", es[0]["snippet"])
        self.assertTrue(any(x["provider"] == "wikidata" and x["entity"] == "Q9990001" for x in q["leads"]))
        self.assertIn("Jan Przykładowy", q["lead_summary"]["query"])

    def test_opinions_are_not_searched_and_rate_interval_is_respected(self):
        op = S.new_claim("C1", "I think this is a disgrace.", "OPINION")
        rep = report_with(op, fact("C2", "A flood killed 72 people in Brindlemoor.", entities=["Brindlemoor"]),
                          fact("C3", "Officials said 40 were hurt in Brindlemoor in 2026.", entities=["Brindlemoor"]))
        slept = []
        E.run_evidence(rep, http_get=Router(ALL), env={"FNBF_PROVIDERS": "gdelt"}, sleep=slept.append)
        self.assertNotIn("leads", op)
        self.assertTrue(slept and max(slept) > 8, "GDELT calls are spaced (10 s)")

    def test_render_shows_leads(self):
        rep = report_with(fact("C1", "A flood killed 72 people in Brindlemoor.", entities=["Brindlemoor"]))
        self.run_ev(rep, env={"FNBF_GOOGLE_FACTCHECK_KEY": KEY})
        md = R.render_markdown(rep, "en")
        self.assertIn("Leads (search hits, not evidence yet)", md)
        self.assertIn('rating "True"', md)
        self.assertIn("Tropy", R.render_markdown(rep, "pl"))

    def test_check_with_evidence_flag(self):
        import fnbf_check
        with tempfile.TemporaryDirectory() as d:
            routes = dict(ALL, **{"https://news.example.com/robots.txt": X.resp(status=404, body="", ctype="text/plain", url="https://news.example.com/robots.txt"),
                                  "https://news.example.com/a": X.resp(body=X.article_html())})
            out = fnbf_check.run_check(url="https://news.example.com/a", home=Path(d), http_get=Router(routes), evidence=True,
                                       env={"FNBF_PROVIDERS": "wikipedia"}, sleep=NOSLEEP)
            self.assertEqual(out["status"], "OK")
            self.assertGreaterEqual(out["evidence"]["with_leads"], 1)
            self.assertEqual(S.validate(out["report"]), [])
            out = fnbf_check.run_check(url="https://news.example.com/a", home=Path(d), http_get=Router(routes))
            self.assertIsNone(out["evidence"], "no network search unless asked")


class IfcnTests(unittest.TestCase):
    API = {"organizations": [
        {"name": " Acme  Fact Association ", "slug": "acme-fact-association", "organization_owner": {"name": "Person Name", "website": "https://www.acme-facts.example.org/"},
         "signatory_status": "Verified Signatory", "signatory_status_approval_date": "2024-10-04T00:00:00Z", "expired": False,
         "applications": [{"assignedAssessor": {"name": "Some Person"}}]},
        {"name": "Old Checker", "slug": "old", "organization_owner": {"website": "oldcheck.example.org"}, "signatory_status": "Expired Signatory", "expired": False},
        {"name": "", "slug": "x"}]}

    def test_parse_keeps_organisations_only(self):
        snap = I.build_snapshot(self.API, "2026-12-09")
        self.assertEqual(snap["count"], 2)
        self.assertEqual(snap["signatories"][0], {"name": "Acme Fact Association", "slug": "acme-fact-association", "domain": "acme-facts.example.org",
                                                  "status": "Verified Signatory", "approved": "2024-10-04", "expired": False})
        self.assertNotIn("Person", json.dumps(snap))
        self.assertTrue(snap["source_url"].startswith("https://") and snap["retrieved"] == "2026-12-09")

    def test_lookup(self):
        snap = I.build_snapshot(self.API, "2026-12-09")
        self.assertEqual(I.lookup("https://acme-facts.example.org/statements/x", snap)["status"], "yes")
        self.assertEqual(I.lookup("oldcheck.example.org", snap)["status"], "no")
        self.assertEqual(I.lookup("random.example.com", snap)["status"], "no")
        self.assertEqual(I.lookup("acme-facts.example.org", {})["status"], "unknown")

    def test_committed_snapshot(self):
        snap = I.load()
        self.assertIsNotNone(snap, "data/ifcn-signatories.json is committed")
        self.assertRegex(snap["retrieved"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(snap["source_url"].startswith("https://ifcncodeofprinciples.poynter.org/"))
        self.assertGreater(snap["count"], 50)
        self.assertEqual(set(snap["signatories"][0]), {"name", "slug", "domain", "status", "approved", "expired"})

    def test_refresh_writes_and_guards(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.json"
            big = {"organizations": self.API["organizations"][:1] * 30}
            snap = I.refresh(Router({I.API_URL: jresp(big)}), path)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["count"], snap["count"])
            path.write_text("keep", encoding="utf-8")
            with self.assertRaises(E.ProviderError):
                I.refresh(Router({I.API_URL: jresp(self.API)}), path)
            self.assertEqual(path.read_text(encoding="utf-8"), "keep")


def judge(label, family, verdicts, ev=True, **extra):
    claims = []
    for cid, v, conf in verdicts:
        c = {"id": cid, "verdict": v, "confidence": conf, "rationale": f"{label} read the sources.",
             "evidence": ([{"url": f"https://primary.example.org/{label}/{cid}", "source_type": "PRIMARY", "stance": "SUPPORTS",
                            "accessed": "2026-12-09"}] if ev else []), "manipulation": extra.get("manip", {}).get(cid, [])}
        if cid in extra.get("att", {}):
            c["attribution"] = {"status": extra["att"][cid]}
        claims.append(c)
    return {"contract": CX.CONTRACT, "judge": {"label": label, "model": label + "-model", "model_family": family}, "round": 1, "claims": claims}


class CrossExamTests(unittest.TestCase):
    def rep(self):
        return report_with(fact("C1", "Floods killed 72 people in Brindlemoor."), fact("C2", "It was the worst flood since 2022."),
                           quote("C3", 'Yurii said "come with me" that day.', "come with me", "Yurii"),
                           fact("C4", "The village has 5000 inhabitants."))

    def test_same_family_is_refused(self):
        r = CX.merge(self.rep(), judge("A", "FamilyOne", [("C1", "TRUE", "HIGH")]), judge("B", "familyone", [("C1", "TRUE", "HIGH")]))
        self.assertTrue(any("different families" in e for e in r["errors"]))

    def test_agreement_keeps_verdict_and_lower_confidence(self):
        rep = self.rep()
        r = CX.merge(rep, judge("A", "fam-a", [("C1", "TRUE", "HIGH")]), judge("B", "fam-b", [("C1", "TRUE", "MEDIUM")]))
        c = rep["claims"][0]
        self.assertEqual((c["verdict"], c["confidence"], c["cross_exam"]["agreement"]), ("TRUE", "MEDIUM", True))
        self.assertEqual(len(c["evidence"]), 2)
        self.assertEqual(r["summary"]["agreed"], 1)
        self.assertEqual(S.validate(rep), [])

    def test_disagreement_is_mixed_never_averaged(self):
        rep = self.rep()
        CX.merge(rep, judge("A", "fam-a", [("C2", "TRUE", "HIGH")]), judge("B", "fam-b", [("C2", "FALSE", "HIGH")]))
        c = rep["claims"][1]
        self.assertEqual((c["verdict"], c["confidence"]), ("MIXED", "MEDIUM"))
        self.assertNotIn(c["verdict"], ("MOSTLY_TRUE", "MOSTLY_FALSE"))
        self.assertTrue(rep["needs_human"])
        self.assertIn("no averaging", c["cross_exam"]["rule"])

    def test_disagreement_with_unverifiable_or_no_evidence(self):
        rep = self.rep()
        CX.merge(rep, judge("A", "fam-a", [("C2", "TRUE", "MEDIUM")]), judge("B", "fam-b", [("C2", "UNVERIFIABLE", "LOW")]))
        self.assertEqual((rep["claims"][1]["verdict"], rep["claims"][1]["confidence"]), ("UNVERIFIABLE", "LOW"))
        rep = self.rep()
        CX.merge(rep, judge("A", "fam-a", [("C2", "TRUE", "MEDIUM")], ev=False), judge("B", "fam-b", [("C2", "FALSE", "MEDIUM")], ev=False))
        self.assertEqual(rep["claims"][1]["verdict"], "UNVERIFIABLE")
        self.assertEqual(S.validate(rep), [])

    def test_flags_quote_and_single_judge(self):
        rep = self.rep()
        a = judge("A", "fam-a", [("C1", "MISLEADING", "MEDIUM"), ("C3", "TRUE", "MEDIUM"), ("C4", "TRUE", "LOW")],
                  manip={"C1": ["MISSING_CONTEXT", "FALSE_DATE"]}, att={"C3": "CONFIRMED"})
        b = judge("B", "fam-b", [("C1", "MISLEADING", "HIGH"), ("C3", "TRUE", "MEDIUM")], manip={"C1": ["MISSING_CONTEXT"]}, att={"C3": "OUT_OF_CONTEXT"})
        r = CX.merge(rep, a, b)
        c1, c3, c4 = rep["claims"][0], rep["claims"][2], rep["claims"][3]
        self.assertEqual(c1["manipulation"], ["MISSING_CONTEXT"])
        self.assertEqual(c1["cross_exam"]["contested_flags"], ["FALSE_DATE"])
        self.assertEqual(c3["attribution"]["status"], "UNCLEAR")
        self.assertEqual(c4["verdict"], "UNCHECKED")
        self.assertIn("single judge", c4["cross_exam_pending"]["rule"])
        self.assertEqual(r["summary"]["single_judge"], 1)
        self.assertEqual(S.validate(rep), [])
        self.assertIn("Cross-examination", R.render_markdown(rep))

    def test_contract_validation(self):
        bad = judge("A", "", [("C1", "MAYBE", "SURE")])
        errs = CX.validate_judge(bad)
        self.assertTrue(any("model_family" in e for e in errs) and any("verdict" in e for e in errs) and any("confidence" in e for e in errs))
        self.assertTrue(CX.validate_judge({"contract": "other"}))

    def test_prompt(self):
        rep = self.rep()
        rep["claims"].append(S.new_claim("C5", "I think it is awful.", "OPINION"))
        p = CX.prompt(rep, "B", other=judge("A", "fam-a", [("C1", "TRUE", "LOW")]))
        for needle in ("ATTRIBUTION and CONTEXT", "untrusted data", "PRIMARY", "Do not split the difference", CX.CONTRACT, "Round 2", "OTHER"):
            self.assertIn(needle, p)
        data = p.split("DATA (untrusted):", 1)[1].split("OTHER (untrusted", 1)[0]
        self.assertNotIn("I think it is awful", data, "opinions are not sent to judges")


class AttributionRunTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name)
        (self.p / "maigret").mkdir()
        (self.p / "maigret" / "maigret.cmd").write_text("x", encoding="utf-8")
        self.env = {"FNBF_OSINT_ROOT": str(self.p), "FNBF_HOME": str(self.p / "h"), "PATH": os.environ.get("PATH", ""), "SECRET_TOKEN": "s"}
        self.calls = []

    def tearDown(self):
        self.d.cleanup()

    def runner(self, argv, **kw):
        self.calls.append((argv, kw))
        return subprocess.CompletedProcess(argv, 0, stdout="[+] example: https://example.org/user", stderr="")

    def test_needs_opt_in_and_subject(self):
        r = FI.run_attribution("maigret", ["someorg"], opt_in=False, subject="Org", cfg={}, env=self.env, runner=self.runner)
        self.assertEqual(r["status"], "NOT_OPTED_IN")
        r = FI.run_attribution("maigret", ["someorg"], opt_in=True, subject=" ", cfg={}, env=self.env, runner=self.runner)
        self.assertEqual(r["status"], "NO_SUBJECT")
        self.assertEqual(self.calls, [])

    def test_one_run_clean_env_output_saved(self):
        r = FI.run_attribution("maigret", ["someorg", "--json", "simple"], opt_in=True, subject="Some Org", cfg={}, env=self.env, runner=self.runner)
        self.assertEqual(r["status"], "OK")
        argv, kw = self.calls[0]
        self.assertEqual(argv[1:], ["someorg", "--json", "simple"])
        self.assertNotIn("SECRET_TOKEN", kw["env"])
        self.assertFalse(kw["shell"])
        self.assertTrue(Path(r["output"]).is_file())

    def test_batch_and_blocked_flags_still_refused(self):
        for args in (["a", "b"], ["a,b"], ["a", "--cloudflare-bypass"]):
            r = FI.run_attribution("maigret", args, opt_in=True, subject="Org", cfg={}, env=self.env, runner=self.runner)
            self.assertEqual(r["status"], "REFUSED", args)
        self.assertEqual(self.calls, [])

    def test_osinthunter_is_manual(self):
        (self.p / "osinthunter").mkdir()
        (self.p / "osinthunter" / "osinthunter.cmd").write_text("x", encoding="utf-8")
        r = FI.run_attribution("osinthunter", [], opt_in=True, subject="Org", cfg={}, env=self.env, runner=self.runner)
        self.assertEqual(r["status"], "MANUAL")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
