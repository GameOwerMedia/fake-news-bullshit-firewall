"""fnbf_deep - wires the research engine (fnbf_research), the answer gate (fnbf_gate), the account check
(fnbf_handles) and the public readers (fnbf_reach) into FNBF. Standard library only.

  fnbf.py research <step> ...        init | plan | results | search | fetch | add-text | tag | read | evidence | gaps |
                                     stop | next-round | status        (the engine, docs/research.md)
  fnbf.py research from-report R.json --run RUN     start a run from the central claims of a report (one sub-question each)
  fnbf.py research attach R.json --run RUN          copy the run's evidence into the claims of the report
  fnbf.py gate check --run RUN --report-json R.json [--strict]    gate the rationale of every claim of a report
  fnbf.py gate check --run RUN --report text.md                   gate a note or answer written with [S#:e#] ids
  fnbf.py handle check --name N --site github ... --purpose "..." --acknowledge-opt-in     one name, on request only
  fnbf.py read web|feed|github|... TARGET                          public readers, one envelope, data blocks

ONE fetcher: every network call of these commands goes through `fetcher()`, which is fnbf_netfetch on top of
fnbf_netguard (the same address guard as `check`). The only exception is the user's own SearXNG instance, named
in the environment (see fnbf_research._plain_get).

Which implementation won where FNBF already had one (also in docs/research.md):
  * quotes: fnbf_verify.quote_check stays the check of a QUOTE claim against a source text in `fnbf_verify.py` and
    in `check`; the gate's G4 (the cited passage is verbatim in the stored page) is a different question and is
    new, so both run: one asks "is the quote in the source", the other "is this sentence carried by its passage".
  * citation support: fnbf_gate G5 (numbers with units, dates, names, negation) replaces fnbf_verify.support for
    sentences written with [S#:e#]; fnbf_verify.support stays for `fnbf_verify.py check` on loose source lists.
  * independence: the run's clusters (near-duplicate text, canonical URL, publisher, wire markers) win for pages
    the engine fetched; fnbf_verify.independence stays for evidence that is only a URL.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import math
import os
import re
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import fnbf_evidence  # noqa: E402
import fnbf_gate  # noqa: E402
import fnbf_handles  # noqa: E402
import fnbf_netfetch  # noqa: E402
import fnbf_reach  # noqa: E402
import fnbf_research  # noqa: E402
import fnbf_schema  # noqa: E402
import fnbf_store  # noqa: E402
from fnbf_store import RunStore, StoreError  # noqa: E402

RUN_ID = re.compile(r"^r-[0-9]{8}-[0-9a-f]{8}$")
MAX_REPORT_BYTES = 12_000_000
GATE_NOTICE = ("This gate reduces unsupported sentences and reports how many it removed or marked. It does not prove that the "
               "sources are right, that the reasoning between them is sound, or that no contrary evidence exists.")


class DeepError(Exception):
    pass


def fetcher():
    """The one fetcher of the new commands: public http(s) only, through the one address guard."""
    return fnbf_netfetch.make_fetcher()


def home(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("FNBF_HOME") or (Path.home() / ".fnbf"))


def runs_dir(env=None) -> Path:
    return home(env) / "runs"


def run_by_id(run_id: str, env=None) -> Path:
    """A run folder by id (the way MCP tools name a run): only ids made by `new_run_id`, only under FNBF_HOME/runs."""
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise DeepError("run must be an id returned by research_init (like r-20261210-1a2b3c4d)")
    p = runs_dir(env) / run_id
    if not p.is_dir():
        raise DeepError(f"no run {run_id}")
    return p


def new_run_id() -> str:
    return "r-" + dt.date.today().strftime("%Y%m%d") + "-" + secrets.token_hex(4)


def _load_report(path: str) -> dict:
    p = Path(path)
    try:
        if p.stat().st_size > MAX_REPORT_BYTES:
            raise DeepError(f"{path} is larger than {MAX_REPORT_BYTES} bytes")
        data = json.loads(p.read_text(encoding="utf-8"))
    except OSError as exc:
        raise DeepError(f"cannot read {path}: {exc.strerror or exc}") from None
    except (ValueError, RecursionError):
        raise DeepError(f"{path} is not valid JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        raise DeepError(f"{path} is not an FNBF report (an object with a claims list)")
    return data


def _write_json(path: str, obj) -> None:
    try:
        Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise DeepError(f"cannot write {path}: {exc.strerror or exc}") from None


# --------------------------------------------------------------------------- report <-> run


WITHHELD = "[text withheld: it contains instruction-like wording]"


def _plain(text, limit: int = 400) -> str:
    """Text taken from a page (the page being checked, or a page the research run fetched) that is shown to the host
    agent OUTSIDE a delimited data block: sub-question text, run titles. Wording that addresses an AI is withheld."""
    t = str(text or "")[:limit]
    return WITHHELD if t and fnbf_research.scan_injection(t) else t


def _centrality(claim: dict) -> int:
    w = claim.get("centrality", 2)
    if w is None:
        return 2
    if isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w) or w not in (1, 2, 3):
        raise DeepError(f"claim {claim.get('id', '?')}: centrality must be 1, 2 or 3")
    return int(w)


def central_claims(report: dict, max_claims: int = 8) -> list[dict]:
    """The claims the research should look at: the same choice `evidence` makes (FACT and QUOTE, not context only,
    most central first)."""
    judged = [c for c in report.get("claims", []) if isinstance(c, dict) and c.get("claim_type") in ("FACT", "QUOTE")
              and not c.get("context_only")]
    return sorted(judged, key=lambda c: (-_centrality(c), int(re.sub(r"\D", "", str(c.get("id", "0"))) or 0)))[:max_claims]


def plan_from_report(report: dict, max_claims: int = 8) -> tuple[dict, dict]:
    """(plan, {"Q1": "C3", ...}): one sub-question per central claim; the query is the one `evidence` would use."""
    subs, mapping = [], {}
    for i, c in enumerate(central_claims(report, max_claims), 1):
        if c.get("claim_type") == "QUOTE" and c.get("quote"):
            who = (c.get("attribution") or {}).get("speaker") or "the named speaker"
            question = f"Did {_plain(who, 120)} say this, and in what context: {_plain(c['quote'])}"
        else:
            question = f"Is this supported by sources: {_plain(c.get('text', ''))}"
        q = fnbf_evidence.query_for(c)
        if q and fnbf_research.scan_injection(q):
            q = ""                                   # a query built from instruction-like wording is not run
        subs.append({"question": question[:400], "queries": [q] if q else [], "primary_type": "", "needs_primary": True})
        mapping[f"Q{i}"] = str(c.get("id", ""))
    return {"subquestions": subs}, mapping


def init_from_report(run: str, report_path: str, question: str = "", max_claims: int = 8, language: str = "") -> dict:
    report = _load_report(report_path)
    plan, mapping = plan_from_report(report, max_claims)
    if not plan["subquestions"]:
        raise DeepError("the report has no FACT or QUOTE claim to research")
    title = _plain((report.get("subject") or {}).get("title"), 200) or "FNBF check"
    lang = language or ((report.get("subject") or {}).get("language") or "en")[:2].lower() or "en"
    store = RunStore.create(run, question or f"Research for the claims of: {title}", lang if lang in ("en", "pl") else "en")
    store.set_plan(plan)
    fnbf_store.atomic_write(store.root / "fnbf_claims.json", json.dumps(mapping).encode("utf-8"))
    return {"run": str(store.root), "subquestions": [{"id": k, "claim": v, "queries": plan["subquestions"][int(k[1:]) - 1]["queries"]}
                                                    for k, v in mapping.items()]}


def _claim_map(store: RunStore) -> dict:
    p = store.root / "fnbf_claims.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def attach(run: str, report_path: str, out_path: str = "") -> dict:
    """Copy the run's evidence items into the claims of the report: url, title, passage, access date, origin cluster,
    and the id S#:e# that a gated sentence cites. The stance is CONTEXT until the analyst decides SUPPORTS or REFUTES."""
    report = _load_report(report_path)
    store = RunStore.open(run)
    mapping = _claim_map(store)
    if not mapping:
        raise DeepError("this run was not started with `research from-report`; there is no claim for its sub-questions")
    by_id = {str(c.get("id")): c for c in report["claims"] if isinstance(c, dict)}
    clusters = store.clusters()
    cluster_of = {m: c["id"] for c in clusters for m in c.get("members", [])}
    added = 0
    for item in store.evidence():
        claim = by_id.get(mapping.get(item.get("subq") or "", ""))
        if claim is None:
            continue
        ref = f"{item['source']}:{item['id']}"
        ev = claim.setdefault("evidence", [])
        if any(isinstance(x, dict) and x.get("run_ref") == ref for x in ev):
            continue
        meta = store.source_meta(item["source"])
        kind = meta.get("kind")
        ev.append({"url": meta.get("final_url") or meta.get("url") or "", "title": _plain(meta.get("title"), 300),
                   "source_type": "PRIMARY" if kind == "primary" else "SECONDARY", "stance": "CONTEXT",
                   "accessed": (meta.get("fetched_at") or dt.date.today().isoformat())[:10],
                   "published": meta.get("published") if re.match(r"^\d{4}-\d{2}-\d{2}$", str(meta.get("published", ""))) else "",
                   "excerpt": item["span"][:600], "origin": cluster_of.get(item["source"]) or meta.get("publisher") or item["source"],
                   "publisher": meta.get("publisher", ""), "run_ref": ref,
                   "note": "from the research run; the stance is not decided by the tool"})
        added += 1
    report["research_run"] = {"folder": store.root.name, "attached_at": dt.date.today().isoformat(), "evidence_items": added}
    _write_json(out_path or report_path, report)
    return {"attached": added, "report": out_path or report_path, "problems": fnbf_schema.validate(report)}


# --------------------------------------------------------------------------- gate on an FNBF report


def _body_only(gated: str, header: dict) -> str:
    """The gated text without the header block and the abstention tail that the gate itself added (the report carries
    one header for all claims). Only those exact blocks are cut: a paragraph of the analyst's own that happens to start
    with the same words stays in the text, and so stays under the gate's verdict."""
    pre = fnbf_gate.render_header(header) + "\n\n"
    if gated.startswith(pre):
        gated = gated[len(pre):]
    if header.get("abstentions"):
        tail = "\n\nNot found in the fetched sources:\n" + "\n".join(f"- {a['question']}" for a in header["abstentions"])
        t = gated.rstrip("\n")
        if t.endswith(tail):
            gated = t[:-len(tail)]
    return gated.strip()


def _gateable(claim: dict) -> bool:
    """A claim is gated when it carries evidence that came from a research run, or its rationale cites run evidence ([S#:e#])."""
    ev = claim.get("evidence") or []
    if any(isinstance(e, dict) and e.get("run_ref") for e in ev):
        return True
    return bool(fnbf_gate.parse_citations(str(claim.get("rationale") or ""))[0])


def gate_report(store: RunStore, report: dict, strict: bool = False, *, verdicts=None, lang: str = "auto", fresh_policy: str = "label",
                strict_untagged: bool = False, min_overlap: float = fnbf_gate.MIN_OVERLAP, entailment_hook=None, crossexam_hooks=None) -> dict:
    """Gate the rationale of every claim. Returns the new report (the input is not changed). Sentences the gate cannot
    support are marked UNSUPPORTED, or removed with strict=True; the removed text is kept in answer_gate for audit."""
    mode = "remove" if strict else "mark"
    new = json.loads(json.dumps(report))
    total = {"sentences": 0, "factual": 0, "labels": {k: 0 for k in fnbf_gate.LABELS}, "unchecked_untagged": 0,
             "first_failing_gate": {g: 0 for g in fnbf_gate.GATES},
             "any_failing_gate": {g: 0 for g in fnbf_gate.GATES}, "removed": 0, "marked": 0,
             "entailment_eligible": 0, "entailment_answered": 0}
    per_claim, cited, surviving, not_gated = {}, set(), set(), []
    header = None
    for c in new["claims"]:
        text = c.get("rationale") if isinstance(c, dict) else None
        if not isinstance(text, str) or not text.strip():
            continue
        cid = str(c.get("id", "?"))
        if not _gateable(c):
            # The rationale is the analyst's own reasoning about evidence that did not come from this run. The gate can only
            # check a sentence against a stored page, so it says so and counts the claim: it is not passed as checked.
            if fnbf_schema.is_judged(c):
                not_gated.append(cid)
            continue
        vs = {k.split(".", 1)[1]: v for k, v in (verdicts or {}).items() if k.startswith(cid + ".")} or None
        out = fnbf_gate.run_gate(store, text, mode, strict_untagged, fresh_policy, min_overlap, lang, vs, entailment_hook, crossexam_hooks)
        h = header = out["header"]
        for k in ("sentences", "factual", "removed", "marked", "unchecked_untagged"):
            total[k] += h[k]
        total["entailment_eligible"] += h.get("entailment_eligible") or 0
        total["entailment_answered"] += h.get("entailment_answered") or 0
        for k, v in h["labels"].items():
            total["labels"][k] += v
        for g, v in h["first_failing_gate"].items():
            total["first_failing_gate"][g] += v
        for g, v in h["any_failing_gate"].items():
            total["any_failing_gate"][g] += v
        for r in out["sentences"]:
            cited.update(r.get("subqs", []))
            if r["label"] in ("SUPPORTED-BY-SPAN", "SINGLE-SOURCE", "CONTESTED"):
                surviving.update(r.get("subqs", []))
        gated = _body_only(out["gated_report"], out["header"])
        dropped = [r["text"].strip() for r in out["sentences"] if r["label"] == "UNSUPPORTED"]
        per_claim[cid] = {"labels": {k: v for k, v in h["labels"].items() if v}, "unchecked_untagged": h["unchecked_untagged"],
                          "unsupported": dropped}
        if gated != text.strip():
            c["rationale_ungated"] = text
            c["rationale"] = gated
    plan = store.plan()["subquestions"]
    total["abstentions"] = [{"subq": s["id"], "question": s["question"]} for s in plan if s["id"] in cited and s["id"] not in surviving]
    hooks = bool(entailment_hook or crossexam_hooks or verdicts)
    ent = "entailment not checked"
    if hooks and total["entailment_eligible"] > 0 and total["entailment_answered"] > 0:
        # The judges are the ones `fnbf crossexam judges` shows. The gate only records what they were, it does not run them:
        # a model call is the host agent's, and a single-family pair is labelled, never passed off as a two-family check.
        import fnbf_crossexam
        jm = fnbf_crossexam.judges_status(home=home())["mode"]
        full = {"two_family": "checked by the supplied judges (G8/G9), two model families",
                "single_family": "checked by the supplied judges (G8/G9), single-family check, lower confidence"}.get(
                    jm, "checked by the supplied judges (G8/G9); the judge families are not configured, so they are not recorded")
        ent = fnbf_gate.entailment_text(True, total["entailment_eligible"], total["entailment_answered"], full)
        if ent != full and ent != "entailment not checked":
            ent += {"two_family": ", two model families", "single_family": ", single-family check, lower confidence"}.get(jm, "")
    total["claims_not_gated"] = not_gated
    total.update(mode=mode, language=(header or {}).get("language", lang), entailment=ent,
                 notice=(header or {}).get("notice", GATE_NOTICE))
    new["answer_gate"] = {"tool": "fnbf gate", "run": store.root.name, "date": dt.date.today().isoformat(), "header": total, "claims": per_claim}
    return new


def judge_pack_report(store: RunStore, report: dict, lang: str = "auto") -> list[dict]:
    out = []
    for c in report.get("claims", []):
        text = c.get("rationale") if isinstance(c, dict) else None
        if isinstance(text, str) and text.strip():
            for item in fnbf_gate.judge_pack(store, text, lang=lang):
                out.append(dict(item, id=f"{c.get('id')}.{item['id']}", claim=c.get("id")))
    return out


def gate_main(argv=None, *, out=None) -> int:
    import argparse
    out = out or sys.stdout
    ap = argparse.ArgumentParser(prog="fnbf gate", description="Answer gate: every factual sentence is checked against the passage it cites. "
                                 "Exit codes: 0 ran, 1 ran and --fail-on-unsupported found unsupported sentences, 2 bad input, 3 internal error.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="gate a finished report (--report-json) or a note (--report) against a run folder")
    p.add_argument("--run", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--report-json", help="an FNBF report.json: the rationale of every claim is gated")
    g.add_argument("--report", help="Markdown or text with [S#:e#] citation ids")
    p.add_argument("--strict", action="store_true", help="remove the sentences that fail (default: mark them UNSUPPORTED)")
    p.add_argument("--strict-untagged", action="store_true",
                   help="require a citation or a tag on every declarative sentence: an untagged sentence with no number, date, name or "
                        "citation is UNSUPPORTED at G2 instead of NON-FACTUAL and not checked (default: it stays NON-FACTUAL and the "
                        "header counts it as not checked)")
    p.add_argument("--fresh-policy", choices=["label", "fail"], default="label")
    p.add_argument("--min-overlap", type=float, default=fnbf_gate.MIN_OVERLAP)
    p.add_argument("--lang", choices=["auto", "en", "pl"], default="auto")
    p.add_argument("--verdicts", help="JSON from the judges: sentence id (for a report: CLAIMID.sN) to {g8, g9}")
    p.add_argument("--out-report", help="write the gated report (JSON for --report-json, text for --report) here")
    p.add_argument("--fail-on-unsupported", action="store_true")
    p = sub.add_parser("judge-pack", help="the sentences and spans a G8/G9 judge should read (feeds `crossexam`)")
    p.add_argument("--run", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--report-json")
    g.add_argument("--report")
    p.add_argument("--lang", choices=["auto", "en", "pl"], default="auto")
    try:
        a = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    try:
        store = RunStore.open(a.run)
        verdicts = None
        if getattr(a, "verdicts", None):
            try:
                verdicts = json.loads(Path(a.verdicts).read_text(encoding="utf-8"))
            except OSError as exc:
                raise DeepError(f"cannot read {a.verdicts}: {exc.strerror or exc}") from None
            except (ValueError, RecursionError):
                raise DeepError(f"{a.verdicts} is not valid JSON") from None
            if not isinstance(verdicts, dict):
                raise DeepError("the verdicts file must be a JSON object")
        if a.report_json:
            report = _load_report(a.report_json)
            if a.cmd == "judge-pack":
                print(json.dumps(judge_pack_report(store, report, a.lang), ensure_ascii=False, indent=1), file=out)
                return 0
            new = gate_report(store, report, a.strict, verdicts=verdicts, lang=a.lang, fresh_policy=a.fresh_policy,
                              strict_untagged=a.strict_untagged, min_overlap=a.min_overlap)
            if a.out_report:
                _write_json(a.out_report, new)
            print(json.dumps({"answer_gate": new["answer_gate"], "report": a.out_report or "(not written: give --out-report)"},
                             ensure_ascii=False, indent=1), file=out)
            return 1 if a.fail_on_unsupported and new["answer_gate"]["header"]["labels"]["UNSUPPORTED"] else 0
        text = fnbf_gate._read_text_file(a.report, fnbf_gate.MAX_REPORT_CHARS)
        if a.cmd == "judge-pack":
            print(json.dumps(fnbf_gate.judge_pack(store, text, lang=a.lang), ensure_ascii=False, indent=1), file=out)
            return 0
        res = fnbf_gate.run_gate(store, text, "remove" if a.strict else "mark", a.strict_untagged, a.fresh_policy, a.min_overlap, a.lang, verdicts)
        if a.out_report:
            try:
                Path(a.out_report).write_text(res["gated_report"], encoding="utf-8")
            except OSError as exc:
                raise DeepError(f"cannot write {a.out_report}: {exc.strerror or exc}") from None
        print(json.dumps(res, ensure_ascii=False, indent=1), file=out)
        return 1 if a.fail_on_unsupported and res["header"]["labels"]["UNSUPPORTED"] else 0
    except (DeepError, fnbf_gate.GateError, StoreError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - one clean line, no traceback
        if os.environ.get("FNBF_DEBUG"):
            raise
        print(f"internal error: {type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        return 3


# --------------------------------------------------------------------------- command line entry points


def research_main(argv, *, out=None) -> int:
    """`fnbf.py research ...`: the engine's steps plus from-report and attach."""
    argv = list(argv or [])
    if argv and argv[0] in ("from-report", "attach"):
        import argparse
        ap = argparse.ArgumentParser(prog="fnbf research " + argv[0])
        ap.add_argument("report")
        ap.add_argument("--run", required=True)
        if argv[0] == "from-report":
            ap.add_argument("--question", default="")
            ap.add_argument("--max-claims", type=int, default=8)
            ap.add_argument("--language", default="")
        else:
            ap.add_argument("--out-report", default="")
        try:
            a = ap.parse_args(argv[1:])
        except SystemExit as exc:
            return 0 if exc.code in (0, None) else 2
        try:
            res = init_from_report(a.run, a.report, a.question, a.max_claims, a.language) if argv[0] == "from-report" else attach(a.run, a.report, a.out_report)
            print(json.dumps(res, ensure_ascii=False, indent=1), file=out or sys.stdout)
            return 0
        except (DeepError, StoreError, fnbf_research.ResearchError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    return fnbf_research.main(argv, http_get=fetcher())


def handle_main(argv) -> int:
    return fnbf_handles.main(list(argv or []), http_get=fetcher())


def read_main(argv) -> int:
    return fnbf_reach.main(list(argv or []), http_get=fetcher())


# --------------------------------------------------------------------------- MCP tools (read-only; see docs/research.md)

READERS = frozenset({"web", "feed", "github", "wikipedia", "wikidata", "hackernews", "bluesky", "mastodon", "doi", "archive",
                     "youtube", "activitypub"})
READER_FLAGS = {"--captions", "--archive-fallback"}


def _capture(main, argv: list, **kw) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv, **kw)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
    return int(code or 0), out.getvalue(), err.getvalue()


def _json_or_error(code: int, out: str, err: str) -> dict:
    try:
        data = json.loads(out) if out.strip() else {}
    except ValueError:
        data = {"output": out[:4000]}
    if not isinstance(data, dict):
        data = {"result": data}
    data["exit"] = code
    if err.strip():
        data["stderr"] = err.strip()[:600]
    return data


def mcp_research_init(question: str, language: str = "en") -> dict:
    if not isinstance(question, str) or not question.strip():
        return {"error": "give the question"}
    rid = new_run_id()
    path = runs_dir() / rid
    path.parent.mkdir(parents=True, exist_ok=True)
    code, out, err = _capture(fnbf_research.main, ["init", "--run", str(path), "--question", question[:1000], "--language",
                                                     language if language in ("en", "pl") else "en"], http_get=fetcher())
    res = _json_or_error(code, out, err)
    res["run"] = rid
    return res


def _engine(run: str, argv: list, *, tmp_json=None) -> dict:
    path = run_by_id(run)
    files = []
    try:
        if tmp_json is not None:
            import tempfile
            for flag, obj in tmp_json.items():
                fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
                json.dump(obj, fh, ensure_ascii=False)
                fh.close()
                files.append(fh.name)
                argv = [fh.name if x == flag else x for x in argv]
        code, out, err = _capture(fnbf_research.main, [argv[0], "--run", str(path), *argv[1:]], http_get=fetcher())
    finally:
        for f in files:
            try:
                os.unlink(f)
            except OSError:
                pass
    return _json_or_error(code, out, err)


def mcp_research_plan(run: str, plan: dict) -> dict:
    return _engine(run, ["plan", "--plan", "@plan"], tmp_json={"@plan": plan})


def mcp_research_results(run: str, query: str, results: list, subq: str = "") -> dict:
    argv = ["results", "--query", query, "--results", "@results"] + (["--subq", subq] if subq else [])
    return _engine(run, argv, tmp_json={"@results": results})


def mcp_research_fetch(run: str, urls: list | None = None, query: str = "", limit: int = 5, subq: str = "") -> dict:
    argv = ["fetch"]
    for u in (urls or [])[:10]:
        argv += ["--url", str(u)]
    if query:
        argv += ["--query", query, "--limit", str(max(1, min(int(limit), 10)))]
    if subq:
        argv += ["--subq", subq]
    return _engine(run, argv)


def mcp_research_read(run: str, source: str, offset: int = 0, max_chars: int = 6000) -> dict:
    return _engine(run, ["read", "--source", source, "--offset", str(int(offset)), "--max-chars", str(max(200, min(int(max_chars), 20000)))])


def mcp_research_evidence(run: str, items: list) -> dict:
    return _engine(run, ["evidence", "--items", "@items"], tmp_json={"@items": items})


def mcp_research_gaps(run: str) -> dict:
    return _engine(run, ["gaps"])


def mcp_research_status(run: str) -> dict:
    return _engine(run, ["status"])


def mcp_research_next_round(run: str) -> dict:
    return _engine(run, ["next-round"])


def mcp_gate_check(run: str, report: str, strict: bool = False, lang: str = "auto", strict_untagged: bool = False) -> dict:
    try:
        store = RunStore.open(run_by_id(run))
        res = fnbf_gate.run_gate(store, report, "remove" if strict else "mark", bool(strict_untagged),
                                 lang=lang if lang in ("auto", "en", "pl") else "auto")
    except (DeepError, fnbf_gate.GateError, StoreError) as exc:
        return {"error": str(exc)}
    return res


def mcp_read_public(reader: str, args: list) -> dict:
    """A public reader, read-only. Only the readers in READERS, only plain arguments: no third-party proxy flag, no tool path."""
    if reader not in READERS:
        return {"error": f"reader must be one of {', '.join(sorted(READERS))}"}
    if not isinstance(args, list) or not args or len(args) > 6 or any(not isinstance(x, str) or not x.strip() or len(x) > 2048 for x in args):
        return {"error": "args must be a short list of strings"}
    clean, i = [], 0
    while i < len(args):
        x = args[i]
        if x.startswith("-"):
            if x in READER_FLAGS:
                clean.append(x)
            elif x == "--lang" and i + 1 < len(args) and re.fullmatch(r"[a-zA-Z-]{2,8}", args[i + 1]):
                clean += [x, args[i + 1]]
                i += 1
            else:
                return {"error": f"option {x[:30]!r} is not available through MCP"}
        else:
            clean.append(x)
        i += 1
    code, out, err = _capture(fnbf_reach.main, [reader, *clean], http_get=fetcher())
    return _json_or_error(code, out, err)
