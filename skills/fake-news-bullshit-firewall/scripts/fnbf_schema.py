"""fnbf_schema - the claim report format and its validator.

One report = one checked item (article, post, video, image or statement) split into atomic claims.
Everything here is offline and has no third-party dependency. The validator enforces the rules of
the verdict scale (see docs/verdict-scale.md): opinions are never "false", a decisive verdict needs
evidence, a high confidence needs a primary source or independent origins, and AI-generation signals
are evidence, never a verdict.

Layout follows the sibling projects' pattern of a machine-readable report next to a rendered one
(compare report.json / report.md in the AI Influencer Bullshit Firewall); the schema itself is new.
"""
from __future__ import annotations

import datetime as _dt
import re
import urllib.parse

SCHEMA_VERSION = "fnbf.report/1"

CLAIM_TYPES = ("FACT", "QUOTE", "OPINION", "PREDICTION", "SATIRE", "QUESTION")
# FACT claims are judged on content. QUOTE claims (an attributed quotation) are judged on ATTRIBUTION and CONTEXT:
# did this person say these words, in this sense? Not on whether what they said is true.
JUDGED = ("FACT", "QUOTE")
ATTRIBUTION_STATUS = ("CONFIRMED", "WRONG_SPEAKER", "ALTERED", "OUT_OF_CONTEXT", "NOT_FOUND", "UNCLEAR")
# Verdicts for judged claims. NOT_A_CLAIM is the only verdict allowed for the other claim types.
DECISIVE = ("TRUE", "MOSTLY_TRUE", "MIXED", "MOSTLY_FALSE", "FALSE", "MISLEADING")
# UNCHECKED is for drafts made by the pipeline: claims extracted, not yet researched. It is not a judgement,
# and a final report may not contain it (validate(report, final=True)).
VERDICTS = DECISIVE + ("UNVERIFIABLE", "UNREACHABLE", "NOT_A_CLAIM", "UNCHECKED")
CONFIDENCE = ("LOW", "MEDIUM", "HIGH")
SOURCE_TYPES = ("PRIMARY", "SECONDARY", "FACT_CHECK", "TERTIARY", "SOCIAL")
STANCES = ("SUPPORTS", "REFUTES", "CONTEXT", "NEUTRAL")
CHECK_KEYS = ("quote", "numbers", "dates", "context", "media")
CHECK_STATUS = ("PASS", "FAIL", "PARTIAL", "NOT_RUN", "N/A")
SUBJECT_TYPES = ("article", "post", "video", "image", "audio", "statement", "other")
IFCN = ("yes", "no", "unknown")

MANIPULATION = {
    "OUT_OF_CONTEXT_QUOTE": "a real quote stripped of the context that changes its meaning",
    "FABRICATED_QUOTE": "a quote nobody can be shown to have said",
    "FALSE_ATTRIBUTION": "a real statement credited to the wrong person, place or organisation",
    "RECYCLED_MEDIA": "an old photo or video presented as new, or as from another event or place",
    "EDITED_MEDIA": "cropped, spliced, retimed, captioned or otherwise altered media",
    "CHERRY_PICKED_DATA": "a true figure chosen to hide the rest of the data",
    "MISLEADING_STATISTIC": "a number without its base, unit, period or comparison",
    "FALSE_DATE": "wrong or invented date or sequence of events",
    "FALSE_LOCATION": "wrong or invented place",
    "FALSE_CAUSALITY": "correlation or timing presented as cause",
    "MISSING_CONTEXT": "technically true, but the missing context reverses the impression",
    "IMPOSTOR_SOURCE": "a fake or look-alike outlet, account or document",
    "SATIRE_AS_NEWS": "satire or parody presented, or taken, as news",
    "HEADLINE_MISMATCH": "the headline claims more than the body supports",
    "SELECTIVE_OMISSION": "relevant facts left out of an otherwise accurate account",
}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")


def _is_http(url) -> bool:
    if not isinstance(url, str):
        return False
    p = urllib.parse.urlsplit(url.strip())
    return p.scheme in ("http", "https") and bool(p.hostname) and not (p.username or p.password)


def _is_date(s) -> bool:
    if not isinstance(s, str) or not DATE_RE.match(s):
        return False
    try:
        _dt.date.fromisoformat(s)
    except ValueError:
        return False
    return True


def new_report(title: str = "", url: str = "", subject_type: str = "article") -> dict:
    """An empty, valid-shaped skeleton for the agent to fill in."""
    return {
        "schema_version": SCHEMA_VERSION,
        "subject": {"title": title, "url": url, "type": subject_type, "author": "", "published": "",
                    "language": "", "retrieved": ""},
        "scope_note": "",
        "claims": [],
        "limitations": [],
        "needs_human": False,
    }


def new_claim(cid: str, text: str, claim_type: str = "FACT") -> dict:
    return {
        "id": cid, "text": text, "quote": "", "location": "", "claim_type": claim_type, "centrality": 2,
        "verdict": "UNCHECKED" if claim_type in JUDGED else "NOT_A_CLAIM", "confidence": "LOW",
        "rationale": "", "evidence": [],
        "checks": {k: {"status": "NOT_RUN", "note": ""} for k in CHECK_KEYS},
        "manipulation": [], "fact_checkers": [], "ai_signals": [],
    }


def make_context_only(claim: dict, why: str) -> dict:
    """A QUOTE kept as context only (a private person's words): not judged, not in the level, not searched."""
    claim["context_only"] = True
    claim["verdict"], claim["confidence"] = "NOT_A_CLAIM", "LOW"
    claim["centrality"] = 1
    claim["rationale"] = claim.get("rationale") or ("Context only: " + why)
    return claim


def is_judged(claim: dict) -> bool:
    return claim.get("claim_type") in JUDGED and not claim.get("context_only")


def independent_origins(evidence: list) -> int:
    """Distinct origins among evidence entries. Entries sharing an 'origin' label count once."""
    seen = set()
    for i, e in enumerate(evidence):
        if isinstance(e, dict):
            seen.add(e.get("origin") or e.get("publisher") or e.get("url") or f"#{i}")
    return len(seen)


def validate(report, final: bool = False) -> list[str]:
    """Return a list of problems; an empty list means the report is valid.
    final=True also rejects UNCHECKED claims (a draft is not a finished fact check)."""
    errs: list[str] = []
    if not isinstance(report, dict):
        return ["report must be a JSON object"]
    if report.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version must be {SCHEMA_VERSION!r}")
    subj = report.get("subject")
    if not isinstance(subj, dict):
        errs.append("subject must be an object")
    else:
        if not (subj.get("title") or subj.get("url")):
            errs.append("subject needs a title or a url")
        if subj.get("url") and not _is_http(subj["url"]):
            errs.append("subject.url must be http(s)")
        if subj.get("type") not in SUBJECT_TYPES:
            errs.append(f"subject.type must be one of {', '.join(SUBJECT_TYPES)}")
    claims = report.get("claims")
    if not isinstance(claims, list):
        errs.append("claims must be a list")
        return errs
    if not isinstance(report.get("limitations", []), list):
        errs.append("limitations must be a list")
    ids = set()
    for n, c in enumerate(claims):
        errs += _claim_errors(c, f"claims[{n}]", ids)
        if final and isinstance(c, dict) and c.get("verdict") == "UNCHECKED":
            errs.append(f"claims[{n}]: UNCHECKED is a draft state; research the claim or mark it UNVERIFIABLE with what was tried")
    return errs


def _claim_errors(c, where: str, ids: set) -> list[str]:
    e: list[str] = []
    if not isinstance(c, dict):
        return [f"{where} must be an object"]
    cid = c.get("id")
    if not isinstance(cid, str) or not ID_RE.match(cid):
        e.append(f"{where}.id must be a short string of letters, digits, '.', '_' or '-'")
    elif cid in ids:
        e.append(f"{where}.id {cid!r} is duplicated")
    else:
        ids.add(cid)
    if not (isinstance(c.get("text"), str) and c["text"].strip()):
        e.append(f"{where}.text is required")
    ctype, verdict, conf = c.get("claim_type"), c.get("verdict"), c.get("confidence")
    if ctype not in CLAIM_TYPES:
        e.append(f"{where}.claim_type must be one of {', '.join(CLAIM_TYPES)}")
    if verdict not in VERDICTS:
        e.append(f"{where}.verdict must be one of {', '.join(VERDICTS)} (AI-generation is evidence, never a verdict)")
    if conf not in CONFIDENCE:
        e.append(f"{where}.confidence must be one of {', '.join(CONFIDENCE)}")
    cent = c.get("centrality", 2)
    if cent not in (1, 2, 3):
        e.append(f"{where}.centrality must be 1, 2 or 3")
    # Opinions, predictions, satire and questions are labelled, not judged.
    if ctype in CLAIM_TYPES and ctype not in JUDGED and verdict != "NOT_A_CLAIM":
        e.append(f"{where}: a {ctype} claim must have verdict NOT_A_CLAIM (an opinion is not false)")
    if ctype in JUDGED and verdict == "NOT_A_CLAIM" and not (ctype == "QUOTE" and c.get("context_only")):
        e.append(f"{where}: a {ctype} claim cannot be NOT_A_CLAIM; use UNVERIFIABLE or classify it again")
    if ctype == "QUOTE":
        if not (isinstance(c.get("quote"), str) and c["quote"].strip()):
            e.append(f"{where}: a QUOTE claim needs the quoted words in quote")
        att = c.get("attribution", {})
        if not isinstance(att, dict):
            e.append(f"{where}.attribution must be an object")
        elif att.get("status") and att["status"] not in ATTRIBUTION_STATUS:
            e.append(f"{where}.attribution.status must be one of {', '.join(ATTRIBUTION_STATUS)}")
    for k, ld in enumerate(c.get("leads", []) or []):
        if not isinstance(ld, dict) or not _is_http(ld.get("url")) or not ld.get("provider"):
            e.append(f"{where}.leads[{k}] needs a provider and an http(s) url")
    cx = c.get("cross_exam")
    if cx is not None:
        fams = [str(j.get("model_family", "")).strip().lower() for j in (cx.get("judges") or []) if isinstance(j, dict)] if isinstance(cx, dict) else []
        single_ok = isinstance(cx, dict) and cx.get("mode") == "single_family" and cx.get("notice") == "single-family check, lower confidence"
        if len(fams) != 2 or not all(fams) or (fams[0] == fams[1] and not single_ok):
            e.append(f"{where}.cross_exam needs two judges from different model families")
    ev = c.get("evidence", [])
    if not isinstance(ev, list):
        e.append(f"{where}.evidence must be a list")
        ev = []
    for k, item in enumerate(ev):
        e += _evidence_errors(item, f"{where}.evidence[{k}]")
    if verdict in DECISIVE:
        if not ev:
            e.append(f"{where}: verdict {verdict} needs at least one evidence entry")
        if not (isinstance(c.get("rationale"), str) and c["rationale"].strip()):
            e.append(f"{where}: verdict {verdict} needs a rationale")
        if conf == "HIGH":
            has_primary = any(isinstance(x, dict) and x.get("source_type") == "PRIMARY" for x in ev)
            if not has_primary and independent_origins(ev) < 2:
                e.append(f"{where}: HIGH confidence needs a PRIMARY source or two independent origins")
    if verdict == "UNCHECKED" and conf != "LOW":
        e.append(f"{where}: an UNCHECKED claim has no evidence yet, so its confidence must be LOW")
    if verdict == "UNVERIFIABLE" and conf == "HIGH":
        e.append(f"{where}: UNVERIFIABLE with HIGH confidence is contradictory; say what would settle it")
    checks = c.get("checks", {})
    if not isinstance(checks, dict):
        e.append(f"{where}.checks must be an object")
    else:
        for key, val in checks.items():
            if key not in CHECK_KEYS:
                e.append(f"{where}.checks.{key} is not one of {', '.join(CHECK_KEYS)}")
            elif not isinstance(val, dict) or val.get("status") not in CHECK_STATUS:
                e.append(f"{where}.checks.{key}.status must be one of {', '.join(CHECK_STATUS)}")
    man = c.get("manipulation", [])
    if not isinstance(man, list) or any(m not in MANIPULATION for m in man):
        e.append(f"{where}.manipulation must be a list of known codes")
    for k, fc in enumerate(c.get("fact_checkers", []) or []):
        w = f"{where}.fact_checkers[{k}]"
        if not isinstance(fc, dict) or not fc.get("org") or not _is_http(fc.get("url")):
            e.append(f"{w} needs org and an http(s) url")
        elif fc.get("ifcn_signatory", "unknown") not in IFCN:
            e.append(f"{w}.ifcn_signatory must be one of {', '.join(IFCN)}")
    for k, sig in enumerate(c.get("ai_signals", []) or []):
        w = f"{where}.ai_signals[{k}]"
        if not isinstance(sig, dict) or not sig.get("signal"):
            e.append(f"{w} needs a signal")
        elif "verdict" in sig or "label" in sig:
            e.append(f"{w}: AI signals are evidence; they carry no verdict or label")
    return e


def _evidence_errors(item, where: str) -> list[str]:
    e: list[str] = []
    if not isinstance(item, dict):
        return [f"{where} must be an object"]
    if not _is_http(item.get("url")):
        e.append(f"{where}.url must be http(s)")
    if item.get("source_type") not in SOURCE_TYPES:
        e.append(f"{where}.source_type must be one of {', '.join(SOURCE_TYPES)}")
    if item.get("stance") not in STANCES:
        e.append(f"{where}.stance must be one of {', '.join(STANCES)}")
    if not _is_date(item.get("accessed")):
        e.append(f"{where}.accessed must be a real date YYYY-MM-DD")
    if item.get("published") and not _is_date(item["published"]):
        e.append(f"{where}.published must be YYYY-MM-DD when given")
    return e
