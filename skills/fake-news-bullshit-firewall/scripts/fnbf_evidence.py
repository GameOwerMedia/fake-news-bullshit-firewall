"""fnbf_evidence - Phase 2 evidence layer: pluggable search providers that turn claims into LEADS.

A lead is a search hit (a ClaimReview, a paper, a statistic, a law, an encyclopedia entry, a news article). It is
NOT evidence: the analyst (or the two judges, fnbf_crossexam) reads it, decides its stance, and only then moves it to
claim["evidence"]. Leads are ordered primary-first and clustered by origin with fnbf_verify.independence, so ten
copies of one wire story count once.

Providers (docs/evidence.md):
  google_factcheck  Google Fact Check Tools API, ClaimReview search    needs FNBF_GOOGLE_FACTCHECK_KEY
  openalex          OpenAlex works search (scholarly)                   keyless (polite pool: FNBF_CONTACT_EMAIL)
  crossref          Crossref works search (scholarly, DOIs)             keyless (polite pool: FNBF_CONTACT_EMAIL)
  wikipedia         Wikipedia page search (en/pl, background)           keyless
  wikidata          Wikidata entity search (who is the speaker)         keyless
  eurostat          Eurostat statistics API for a few core datasets      keyless
  isap              Polish Journal of Laws (Dz.U.) via api.sejm.gov.pl   keyless
  gdelt             GDELT DOC 2.0 news search                           keyless, strict rate limit
FNBF_PROVIDERS (comma list) limits which run. Nothing is required: a provider without its key is "not configured",
a failing provider is recorded and skipped, a rate-limited one is stopped for the rest of the run.
Keys come from the environment only, never from the repo, and never appear in logs or reports.
API answers are untrusted data. Stdlib only.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import time
import urllib.parse

import fnbf_claims
import fnbf_fetch
import fnbf_ifcn
import fnbf_verify

MAX_LEADS = 8
SOURCE_RANK = {"PRIMARY": 0, "FACT_CHECK": 1, "SECONDARY": 2, "TERTIARY": 3, "SOCIAL": 4}
SCIENCE_CUES = ("study", "research", "scientist", "researchers", "journal", "paper", "trial", "university", "published in",
                "badani", "naukowc", "uczeni", "czasopism", "uniwersytet")
LEGAL_CUES = ("ustaw", "rozporządz", "kodeks", "dz.u", "dziennik ustaw", "konstytucj", "nowelizacj")
EUROSTAT = (
    # (cues, dataset, fixed filters, label)
    (("unemploy", "jobless", "bezroboci"), "une_rt_m", {"sex": "T", "age": "TOTAL", "unit": "PC_ACT", "s_adj": "SA"}, "unemployment rate"),
    # prc_hicp_manr (ECOICOP 1) stops at 2025-12; prc_hicp_minr (ECOICOP 2) is its current equivalent.
    (("inflation", "consumer prices", "inflacj", "ceny konsument"), "prc_hicp_minr", {"coicop18": "TOTAL", "unit": "RCH_A"}, "HICP inflation, annual rate"),
    (("population", "inhabitants", "ludnoś", "mieszkańc"), "demo_pjan", {"sex": "T", "age": "TOTAL", "unit": "NR"}, "population on 1 January"),
)
GEO = {"poland": "PL", "polska": "PL", "polsce": "PL", "germany": "DE", "niemc": "DE", "france": "FR", "francj": "FR",
       "italy": "IT", "włoch": "IT", "spain": "ES", "hiszpan": "ES", "czech": "CZ", "czech republic": "CZ", "hungary": "HU",
       "węgr": "HU", "ukraine": "UA", "ukrain": "UA", "sweden": "SE", "szwecj": "SE", "netherlands": "NL", "holandi": "NL"}
STOP = set("the a an and or but of in on at to for from by with that this these those was were is are be been has have had "
           "it its as not no said says told also more than into over about after before their there they he she we you "
           "oraz ale nie się jest był była było są to na w z do od za że jak przez dla po".split())


class ProviderError(Exception):
    pass


class RateLimited(ProviderError):
    def __init__(self, msg, retry_after=None):
        super().__init__(msg)
        self.retry_after = retry_after


# --------------------------------------------------------------------------- queries


def keywords(text: str, n: int = 8) -> list[str]:
    words = re.findall(r"[\wąćęłńóśźż'’-]+", text)
    out = []
    for w in words:
        if w.lower() in STOP or len(w) < 3 or w.lower() in (x.lower() for x in out):
            continue
        out.append(w)
    caps = [w for w in out if w[:1].isupper()]
    nums = [w for w in out if any(ch.isdigit() for ch in w)]
    rest = [w for w in out if w not in caps and w not in nums]
    return (caps[:4] + nums[:2] + rest)[:n]


def query_for(claim: dict) -> str:
    if claim.get("claim_type") == "QUOTE" and claim.get("quote"):
        q = " ".join(claim["quote"].split()[:12])
        sp = (claim.get("attribution") or {}).get("speaker", "")
        return (sp + " " + q).strip()
    return " ".join(keywords(claim.get("text", "")))


def _strip(s) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()


def _date(s) -> str:
    s = str(s or "")
    m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", s)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def _lang(report: dict) -> str:
    lang = (report.get("subject", {}).get("language") or "en")[:2].lower()
    return lang if lang in ("en", "pl") else "en"


# --------------------------------------------------------------------------- providers
# Each provider: name, needs (env var or None), applies(claim, ctx) -> bool, requests(claim, ctx) -> [url],
# parse(json, claim, ctx) -> [hit]. ctx = {"lang", "env", "contact"}.


def _hit(provider, kind, source_type, url, title="", publisher="", date="", snippet="", **extra):
    h = {"provider": provider, "kind": kind, "source_type": source_type, "url": url, "title": _strip(title)[:240],
         "publisher": _strip(publisher)[:120], "date": _date(date), "snippet": _strip(snippet)[:300]}
    h.update({k: v for k, v in extra.items() if v not in (None, "")})
    return h


def _gfc_requests(claim, ctx):
    q = urllib.parse.quote(query_for(claim)[:200])
    lang = ctx["lang"]
    return [f"https://factchecktools.googleapis.com/v1alpha1/claims:search?query={q}&languageCode={lang}&pageSize=5&key="
            + urllib.parse.quote(ctx["env"].get("FNBF_GOOGLE_FACTCHECK_KEY", ""))]


def _gfc_parse(j, claim, ctx):
    out = []
    for cl in (j.get("claims") or [])[:5]:
        for rv in (cl.get("claimReview") or [])[:2]:
            if not rv.get("url"):
                continue
            pub = rv.get("publisher") or {}
            out.append(_hit("google_factcheck", "claimreview", "FACT_CHECK", rv["url"], rv.get("title") or cl.get("text"),
                            pub.get("name") or pub.get("site"), rv.get("reviewDate"), cl.get("text"),
                            rating=_strip(rv.get("textualRating"))[:80], claimant=_strip(cl.get("claimant"))[:80],
                            reviewer_site=pub.get("site", "")))
    return out


def _science(claim, ctx):
    low = claim.get("text", "").lower()
    return any(c in low for c in SCIENCE_CUES)


def _mailto(ctx) -> str:
    """Optional polite-pool parameter; only when the user sets FNBF_CONTACT_EMAIL."""
    c = (ctx.get("contact") or "").strip()
    return f"&mailto={urllib.parse.quote(c)}" if c else ""


def _openalex_requests(claim, ctx):
    q = urllib.parse.quote(" ".join(keywords(claim.get("text", ""), 8)))
    return [f"https://api.openalex.org/works?search={q}&per-page=3{_mailto(ctx)}"]


def _openalex_parse(j, claim, ctx):
    out = []
    for w in (j.get("results") or [])[:3]:
        url = w.get("doi") or w.get("id")
        if not url:
            continue
        src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "")
        out.append(_hit("openalex", "scholarly", "PRIMARY", url, w.get("display_name"), src, w.get("publication_date")))
    return out


def _crossref_requests(claim, ctx):
    q = urllib.parse.quote(" ".join(keywords(claim.get("text", ""), 8)))
    return [f"https://api.crossref.org/works?query={q}&rows=3{_mailto(ctx)}"]


def _crossref_parse(j, claim, ctx):
    out = []
    for it in ((j.get("message") or {}).get("items") or [])[:3]:
        if not it.get("URL"):
            continue
        parts = ((it.get("issued") or {}).get("date-parts") or [(None,)])[0]
        date = "-".join(f"{int(x):02d}" for x in parts if x) if parts and parts[0] else ""
        date = date if len(date) == 10 else ""
        out.append(_hit("crossref", "scholarly", "PRIMARY", it["URL"], (it.get("title") or [""])[0],
                        (it.get("container-title") or [""])[0], date, it.get("type", "")))
    return out


def _wiki_requests(claim, ctx):
    q = urllib.parse.quote(" ".join(keywords(claim.get("text", ""), 5)))
    return [f"https://{ctx['lang']}.wikipedia.org/w/rest.php/v1/search/page?q={q}&limit=2"]


def _wiki_parse(j, claim, ctx):
    out = []
    for pg in (j.get("pages") or [])[:2]:
        if not pg.get("key"):
            continue
        url = f"https://{ctx['lang']}.wikipedia.org/wiki/" + urllib.parse.quote(pg["key"])
        out.append(_hit("wikipedia", "reference", "TERTIARY", url, pg.get("title"), "Wikipedia", "",
                        (pg.get("description") or "") + " " + (pg.get("excerpt") or "")))
    return out


def _speaker_or_entity(claim):
    sp = (claim.get("attribution") or {}).get("speaker", "")
    if sp:
        return sp
    ents = ((claim.get("extraction") or {}).get("checkable") or {}).get("entities") or []
    return ents[0] if ents else ""


def _wikidata_requests(claim, ctx):
    who = _speaker_or_entity(claim)
    if not who:
        return []
    return [f"https://www.wikidata.org/w/api.php?action=wbsearchentities&search={urllib.parse.quote(who)}"
            f"&language={ctx['lang']}&format=json&limit=2"]


def _wikidata_parse(j, claim, ctx):
    out = []
    for e in (j.get("search") or [])[:2]:
        if not e.get("id"):
            continue
        out.append(_hit("wikidata", "entity", "TERTIARY", f"https://www.wikidata.org/wiki/{e['id']}", e.get("label"),
                        "Wikidata", "", e.get("description"), entity=e["id"]))
    return out


def _eurostat_pick(claim):
    low = " " + claim.get("text", "").lower() + " "
    if not re.search(r"\d", low):
        return None
    for cues, code, filters, label in EUROSTAT:
        if any(c in low for c in cues):
            geo = next((g for k, g in GEO.items() if k in low), "EU27_2020")
            return code, dict(filters, geo=geo), label
    return None


def _eurostat_requests(claim, ctx):
    pick = _eurostat_pick(claim)
    if not pick:
        return []
    code, filters, _ = pick
    q = urllib.parse.urlencode(dict(filters, lang="EN", lastTimePeriod="3"))  # the newest month may not be published for every country yet
    return [f"https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{code}?{q}"]


def _eurostat_parse(j, claim, ctx):
    pick = _eurostat_pick(claim)
    if not pick or not isinstance(j, dict) or "label" not in j:
        return []
    code, filters, label = pick
    cat = (((j.get("dimension") or {}).get("time") or {}).get("category") or {})
    index = cat.get("index") or {k: n for n, k in enumerate(cat.get("label", {}))}
    by_pos = {int(k): v for k, v in (j.get("value") or {}).items() if str(k).isdigit() and v is not None}
    latest = max(by_pos) if by_pos else None
    period = next((k for k, n in index.items() if n == latest), "?") if latest is not None else "?"
    value = by_pos.get(latest, "?") if latest is not None else "?"
    snippet = f"{j.get('label')} ({filters.get('geo')}): latest {period} = {value}; updated {str(j.get('updated', ''))[:10]}"
    url = f"https://ec.europa.eu/eurostat/databrowser/view/{code}/default/table"
    return [_hit("eurostat", "statistic", "PRIMARY", url, f"Eurostat {code}: {label}", "Eurostat", j.get("updated"), snippet, dataset=code)]


def _isap_applies(claim, ctx):
    low = claim.get("text", "").lower()
    return any(c in low for c in LEGAL_CUES) and bool(re.search(r"\b(19[5-9]\d|20[0-4]\d)\b", low))


def _isap_requests(claim, ctx):
    years = re.findall(r"\b(19[5-9]\d|20[0-4]\d)\b", claim.get("text", ""))
    # The search endpoint of api.sejm.gov.pl answered "Request Rejected" in testing; the per-year list works.
    return [f"https://api.sejm.gov.pl/eli/acts/DU/{y}" for y in dict.fromkeys(years)][:2]


def _isap_parse(j, claim, ctx):
    words = {w.lower() for w in keywords(claim.get("text", ""), 12) if not w[:1].isdigit()}
    scored = []
    for it in (j.get("items") or []):
        title = it.get("title", "")
        tw = set(re.findall(r"[\wąćęłńóśźż]+", title.lower()))
        overlap = len({w for w in words if any(t.startswith(w[:6]) for t in tw)})
        if overlap >= 2 and it.get("address"):
            scored.append((overlap, it))
    out = []
    for _, it in sorted(scored, key=lambda x: -x[0])[:3]:
        url = "https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=" + urllib.parse.quote(it["address"])
        out.append(_hit("isap", "law", "PRIMARY", url, it.get("title"), it.get("displayAddress") or "Dz.U.",
                        it.get("promulgation") or it.get("announcementDate"), it.get("status", "")))
    return out


def _gdelt_requests(claim, ctx):
    if claim.get("claim_type") == "QUOTE" and claim.get("quote") and len(claim["quote"].split()) >= 4:
        q = '"' + " ".join(re.findall(r"[\wąćęłńóśźż']+", claim["quote"])[:8]) + '"'
    else:
        q = " ".join(keywords(claim.get("text", ""), 5))
    return ["https://api.gdeltproject.org/api/v2/doc/doc?query=" + urllib.parse.quote(q)
            + "&mode=artlist&format=json&maxrecords=5&sort=hybridrel"]


def _gdelt_parse(j, claim, ctx):
    out = []
    for a in (j.get("articles") or [])[:5]:
        if not a.get("url"):
            continue
        out.append(_hit("gdelt", "news", "SECONDARY", a["url"], a.get("title"), a.get("domain"), a.get("seendate"),
                        a.get("sourcecountry", "")))
    return out


ALWAYS = lambda claim, ctx: True  # noqa: E731
PROVIDERS = (
    dict(name="google_factcheck", needs="FNBF_GOOGLE_FACTCHECK_KEY", applies=ALWAYS, requests=_gfc_requests, parse=_gfc_parse, interval=0.5),
    dict(name="openalex", needs=None, applies=_science, requests=_openalex_requests, parse=_openalex_parse, interval=0.2),
    dict(name="crossref", needs=None, applies=_science, requests=_crossref_requests, parse=_crossref_parse, interval=0.5),
    dict(name="wikipedia", needs=None, applies=ALWAYS, requests=_wiki_requests, parse=_wiki_parse, interval=0.2),
    dict(name="wikidata", needs=None, applies=lambda c, x: bool(_speaker_or_entity(c)), requests=_wikidata_requests, parse=_wikidata_parse, interval=0.2),
    dict(name="eurostat", needs=None, applies=lambda c, x: _eurostat_pick(c) is not None, requests=_eurostat_requests, parse=_eurostat_parse, interval=0.5),
    dict(name="isap", needs=None, applies=_isap_applies, requests=_isap_requests, parse=_isap_parse, interval=1.0, max_bytes=12_000_000),
    # GDELT asks for at most one request every 5 s; FNBF keeps 10 s, waits once after a 429 (Retry-After, else 30 s, at most 60 s)
    # and switches the provider off for the run if the second try is refused too.
    dict(name="gdelt", needs=None, applies=ALWAYS, requests=_gdelt_requests, parse=_gdelt_parse, interval=10.0, backoff=30.0),
)
NAMES = tuple(p["name"] for p in PROVIDERS)


def provider_status(env=None) -> list[dict]:
    """Which providers would run: name, keyless or the env var it needs, configured or not. Names only, never values."""
    env = os.environ if env is None else env
    wanted = _wanted(env)
    rows = []
    for p in PROVIDERS:
        configured = not p["needs"] or bool(env.get(p["needs"]))
        rows.append({"name": p["name"], "needs": p["needs"], "configured": configured, "enabled": p["name"] in wanted and configured})
    return rows


def _wanted(env) -> set:
    raw = (env.get("FNBF_PROVIDERS") or "").strip()
    if not raw:
        return set(NAMES)
    return {x.strip() for x in raw.split(",") if x.strip() in NAMES}


def _redact(text: str, env) -> str:
    key = env.get("FNBF_GOOGLE_FACTCHECK_KEY") or ""
    text = re.sub(r"([?&]key=)[^&\s]+", r"\1REDACTED", str(text))
    return text.replace(key, "REDACTED") if key else text


def api_get(url: str, http_get, max_bytes: int = 3_000_000, timeout: int = 25) -> dict:
    try:
        r = http_get(url, timeout, max_bytes)
    except fnbf_fetch.FetchError as e:
        raise ProviderError(f"unreachable: {str(e)[:100]}") from None
    if r.status == 429:
        ra = str((r.headers or {}).get("retry-after", "")).strip()
        raise RateLimited("HTTP 429 (rate limited)", float(ra) if ra.replace(".", "", 1).isdigit() else None)
    if r.status >= 400:
        raise ProviderError(f"HTTP {r.status}")
    body = r.body.decode("utf-8", "replace")
    try:
        return json.loads(body)
    except ValueError:
        head = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body[:300])).strip()[:80]
        raise ProviderError(f"not a JSON answer (the API refused or changed): {head}") from None


def _cluster(leads: list[dict]) -> int:
    if not leads:
        return 0
    srcs = [fnbf_verify.Source(ld["url"], title=ld.get("title", ""), text=(ld.get("title", "") + " " + ld.get("snippet", "")).strip())
            for ld in leads]
    clusters = fnbf_verify.independence(srcs)
    for n, c in enumerate(clusters, 1):
        for m in c["members"]:
            leads[m]["origin"] = f"origin-{n}"
    return len(clusters)


PUBLIC_DESC = ("politician", "minister", "president", "prime minister", "member of", "spokes", "official", "diplomat", "mayor",
               "party", "organization", "organisation", "agency", "government", "military", "general", "senator", "governor",
               "journalist", "polityk", "minister", "prezydent", "premier", "poseł", "partia", "urzędnik", "organizacja")


def _speaker_from_wikidata(claim: dict, per: dict, leads: list) -> None:
    """For a QUOTE whose speaker kind is unknown: a Wikidata entity described as a public role makes it public;
    no entity at all makes it private (context only). A hint for the analyst, recorded in the attribution."""
    att = claim.get("attribution") or {}
    if claim.get("claim_type") != "QUOTE" or att.get("speaker_kind") not in ("unknown", None) or not att.get("speaker"):
        return
    if "wikidata" not in per:
        return
    wd = [x for x in leads if x["provider"] == "wikidata"]
    if any(any(d in (x.get("snippet") or "").lower() for d in PUBLIC_DESC) for x in wd):
        att["speaker_kind"], att["speaker_kind_source"] = "public", "wikidata"
    elif per.get("wikidata", 0) == 0:
        att["speaker_kind"], att["speaker_kind_source"] = "private", "wikidata: no entity"
        import fnbf_schema
        fnbf_schema.make_context_only(claim, "no public entity found for the speaker (Wikidata); kept as context")


def run_evidence(report: dict, *, http_get=fnbf_fetch.default_get, env=None, sleep=time.sleep, max_claims: int = 8,
                 providers=None, ifcn=None) -> dict:
    """Adds claim['leads'] and claim['lead_summary'] to the most central judged claims; returns the run log."""
    env = os.environ if env is None else env
    wanted = set(providers) & set(NAMES) if providers else _wanted(env)
    ctx = {"lang": _lang(report), "env": env, "contact": env.get("FNBF_CONTACT_EMAIL") or ""}
    status = {}
    for p in PROVIDERS:
        if p["name"] not in wanted:
            status[p["name"]] = "disabled (FNBF_PROVIDERS)"
        elif p["needs"] and not env.get(p["needs"]):
            status[p["name"]] = f"not configured ({p['needs']})"
        else:
            status[p["name"]] = "ok"
    active = [p for p in PROVIDERS if status[p["name"]] == "ok"]
    judged = [c for c in report.get("claims", []) if c.get("claim_type") in ("FACT", "QUOTE") and not c.get("context_only")]
    targets = sorted(judged, key=lambda c: (-c.get("centrality", 2), int(re.sub(r"\D", "", c.get("id", "0")) or 0)))[:max_claims]
    last_call: dict = {}
    calls = errors = 0
    cache: dict = {}
    for c in targets:
        leads, per, errs = [], {}, {}
        for p in active:
            if status[p["name"]] != "ok" or not p["applies"](c, ctx):
                continue
            for url in p["requests"](c, ctx):
                wait = p["interval"] - (time.monotonic() - last_call.get(p["name"], -1e9))
                if wait > 0:
                    sleep(wait)
                try:
                    if url not in cache:
                        calls += 1
                        try:
                            cache[url] = api_get(url, http_get, p.get("max_bytes", 3_000_000))
                        except RateLimited as first:
                            if not p.get("backoff"):
                                raise
                            sleep(min(60.0, first.retry_after or p["backoff"]))
                            calls += 1
                            cache[url] = api_get(url, http_get, p.get("max_bytes", 3_000_000))
                    hits = p["parse"](cache[url], c, ctx)
                except RateLimited as e:
                    status[p["name"]] = f"stopped: {e}" + (" after one backoff" if p.get("backoff") else "")
                    errs[p["name"]] = str(e)
                    errors += 1
                    break
                except (ProviderError, AttributeError, TypeError, KeyError, ValueError) as e:
                    errs[p["name"]] = _redact(f"{type(e).__name__}: {e}", env)[:160]
                    errors += 1
                    continue
                finally:
                    last_call[p["name"]] = time.monotonic()
                per[p["name"]] = per.get(p["name"], 0) + len(hits)
                leads += hits
        seen, uniq = set(), []
        for ld in leads:
            key = fnbf_verify.canonical(ld["url"])
            if key in seen:
                continue
            seen.add(key)
            if ld["kind"] == "claimreview":
                ld["ifcn_signatory"] = fnbf_ifcn.lookup(ld.get("reviewer_site") or ld["url"], ifcn)["status"]
            uniq.append(ld)
        uniq.sort(key=lambda ld: (SOURCE_RANK.get(ld["source_type"], 9), NAMES.index(ld["provider"]) if ld["provider"] in NAMES else 99))
        uniq = uniq[:MAX_LEADS]
        _speaker_from_wikidata(c, per, uniq)
        origins = _cluster(uniq)
        c["leads"] = uniq
        c["lead_summary"] = {"query": query_for(c)[:200], "hits": per, "errors": errs,
                             "claimreview": sum(1 for x in uniq if x["kind"] == "claimreview"),
                             "primary": sum(1 for x in uniq if x["source_type"] == "PRIMARY"), "origins": origins,
                             "note": "leads are search hits: read them, then move what holds up into evidence with a stance"}
    log = {"date": dt.date.today().isoformat(), "providers": status, "claims_queried": len(targets), "calls": calls,
           "errors": errors, "with_leads": sum(1 for c in targets if c.get("leads")),
           "with_claimreview": sum(1 for c in targets if (c.get("lead_summary") or {}).get("claimreview"))}
    report["evidence_run"] = log
    lim = report.setdefault("limitations", [])
    note = ("Leads come from search providers (" + ", ".join(k for k, v in status.items() if v == "ok" or v.startswith("stopped")) +
            "); they are not evidence until read. A ClaimReview hit may concern a similar, not the same, claim.")
    lim[:] = [x for x in lim if not str(x).startswith("Leads come from search providers")] + [note]
    return log
