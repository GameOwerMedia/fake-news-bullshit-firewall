#!/usr/bin/env python3
"""fnbf - Fake News Bullshit Firewall: engine entry point.

The research itself (finding primary sources, reading pages, judging) is done by the agent following
SKILL.md; this CLI gives it the mechanical tools: claim candidates, the report schema, validation, the
BULLSHIT LEVEL, the rendered report, public-page and media intake, evidence leads and cross-examination.
The pattern (one script, subcommands, report.json + report.md, state in a home folder) mirrors the sibling
AI Influencer Bullshit Firewall; no code is imported from it.

  fnbf.py doctor                         what is installed, where state lives, optional integrations
  fnbf.py aibf signals|fetch|repo|doctor ...   optional: the sibling AIBF as an external CLI (FNBF_AIBF)
  fnbf.py claims --text "..." | --file F  claim candidates (type guess, what is checkable)
  fnbf.py intake --text/--file ... [--title T] [--url U]   new check folder with a report skeleton
  fnbf.py template                       an empty report.json skeleton
  fnbf.py validate report.json           schema and verdict-scale rules
  fnbf.py level report.json              BULLSHIT LEVEL and its parts
  fnbf.py render report.json [--lang en|pl] [--out report.md]
  fnbf.py quote find "<words>" --speaker S [--claimed-source U] [--claimed-date D]   research plan for a QUOTE claim (docs/quotes.md)
  fnbf.py screenshot IMAGE [--claimed-url U] [--claimed-date D] [--claimed-handle H] [--ocr-text T]   offline hints for a screenshot (docs/media.md)
  fnbf.py trend --posts FILE [--now T] [--report R --claim ID]   is a topic pushed? posts you collected (docs/trend.md)
  fnbf.py deepfake [--report R | --provenance FILE | --file MEDIA]   provenance already read; detectors not implemented (docs/modules.md)
  fnbf.py guru [--inputs FILE | --text-file F] [--blocklist-format F] [--to-report R]   a course or coach: evidence, never a verdict (docs/modules.md)
  fnbf.py family report.json [--write]   the bf.verdict/1 block for the other tools of the family (docs/shared-rules.md)
  fnbf.py check <url> | --text/--file    fetch a public page (or take pasted text), extract claims, write report.json + report.md
  fnbf.py check <video-url> | --file V  Phase 3: public video or media file -> frames, OCR, transcript, claims, media hints
  fnbf.py evidence report.json [--providers a,b]   Phase 2: leads from search providers (docs/evidence.md)
  fnbf.py ifcn info|lookup <domain>|refresh          IFCN signatories snapshot
  fnbf.py crossexam contract|judges|prompt|merge            two-judge cross-examination (docs/cross-exam.md)
  fnbf.py attribution maigret <user> --opt-in --subject S   opt-in public-account check
  fnbf.py mcp                            stdio MCP server (optional: pip install "fnbf[mcp]")
Source and quote checks live in fnbf_verify.py.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python -I does not add the script folder

import fnbf_check  # noqa: E402
import fnbf_media  # noqa: E402
import fnbf_claims  # noqa: E402
import fnbf_crossexam  # noqa: E402
import fnbf_evidence  # noqa: E402
import fnbf_ifcn  # noqa: E402
import fnbf_integrations  # noqa: E402
import fnbf_render  # noqa: E402
import fnbf_schema  # noqa: E402

__version__ = "0.4.0"
OPTIONAL_TOOLS = ("yt-dlp", "ffmpeg", "ffprobe", "exiftool", "c2patool", "gh")
OPTIONAL_ENV = ("FNBF_HOME", "FNBF_BLOCKLIST", "FNBF_JUDGE_A", "FNBF_JUDGE_B", "FNBF_ALLOW_SINGLE_FAMILY", "FNBF_PROVIDERS", "FNBF_CONTACT_EMAIL")


def home() -> Path:
    return Path(os.environ.get("FNBF_HOME") or (Path.home() / ".fnbf"))


class CliError(Exception):
    """A problem with the user's input or files: one clear line on stderr, exit code 2, no traceback."""


def _read_file(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise CliError(f"cannot read {path}: {exc.strerror or type(exc).__name__}") from None


def _read_text(a) -> str:
    if getattr(a, "file", None):
        return _read_file(a.file)
    if getattr(a, "text", None):
        return a.text
    raise CliError("give --text or --file")


def _load(path: str) -> dict:
    """A JSON object from a file: a missing file, bad JSON, absurd nesting or a non-object is a CliError."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        why = exc.strerror if isinstance(exc, OSError) and exc.strerror else (
            "JSON nested too deeply" if isinstance(exc, RecursionError) else str(exc)[:160] or type(exc).__name__)
        raise CliError(f"cannot read {path}: {why}") from None
    if not isinstance(data, dict):
        raise CliError(f"{path}: expected a JSON object, found a {type(data).__name__}")
    return data


def cmd_doctor(_a) -> int:
    print(f"fnbf {__version__}, python {sys.version.split()[0]} ({'ok' if sys.version_info >= (3, 11) else 'needs 3.11+'})")
    print(f"state folder: {home()}")
    media_tools = fnbf_media.tool_paths()  # PATH, env or integrations.json, as the pipeline sees them
    for t in OPTIONAL_TOOLS:
        hit = (media_tools.get(t) or {}).get("found") if t in media_tools else bool(shutil.which(t))
        print(f"  {t:10} {'found' if hit else 'not installed (optional)'}")
    for v in OPTIONAL_ENV:
        print(f"  {v:15} {'set' if os.environ.get(v) else 'not set'}")  # names only, never values
    try:
        import mcp  # noqa: F401
        print("  mcp sdk    found")
    except ImportError:
        print("  mcp sdk    not installed (optional: pip install \"fnbf[mcp]\")")
    print("evidence providers (Phase 2):")
    for p in fnbf_evidence.provider_status():
        need = f"needs {p['needs']} ({'set' if p['configured'] else 'not set'})" if p["needs"] else "keyless"
        print(f"  {p['name']:17} {'enabled' if p['enabled'] else 'off':8} {need}")
    snap = fnbf_ifcn.load()
    print(f"  IFCN snapshot     {snap['count']} signatories, retrieved {snap['retrieved']}" if snap else "  IFCN snapshot     missing (fnbf.py ifcn refresh)")
    for line in fnbf_integrations.report_lines():
        print(line)
    import fnbf_modules
    for line in fnbf_modules.doctor_lines():
        print(line)
    return 0


def cmd_aibf(a) -> int:
    res = fnbf_integrations.run_aibf(a.aibf_args)
    if res["status"] in ("NOT_ALLOWED", "NOT_CONFIGURED", "TIMEOUT"):
        print(f"aibf: {res['status']}: {res.get('hint', '')}", file=sys.stderr)
        return 3
    print(res.get("stdout", ""), end="")
    if res.get("stderr"):
        print(res["stderr"], file=sys.stderr, end="")
    return 0 if res["ok"] else 1


def cmd_claims(a) -> int:
    cands = fnbf_claims.candidates(_read_text(a), a.url or "")
    if a.json:
        print(json.dumps(cands, ensure_ascii=False, indent=1))
        return 0
    for c in cands:
        k = c["checkable"]
        bits = [f"{n}:{len(v)}" for n, v in k.items() if v]
        flags = (" SPLIT?" if c["consider_splitting"] else "") + (" INJECTION-HINT" if c["injection_hint"] else "")
        print(f"{c['id']:>4} [{c['type_guess']:10}] {c['text'][:110]}{'...' if len(c['text']) > 110 else ''}  ({', '.join(bits) or 'nothing checkable'}){flags}")
    print("\nThese are candidates, not claims: the analyst decides the final list and types.")
    return 0


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "item"


def cmd_intake(a) -> int:
    text = _read_text(a)
    cands = fnbf_claims.candidates(text, a.url or "")
    rep = fnbf_schema.new_report(a.title or "", a.url or "", a.type)
    rep["subject"]["retrieved"] = dt.date.today().isoformat()
    for c in cands:
        t = c["type_guess"]
        claim = fnbf_schema.new_claim(c["id"], c["text"], t)
        rep["claims"].append(claim)
    rep["limitations"].append("Skeleton from fnbf intake: claims are unverified candidates until the analyst has checked each one.")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = home() / "checks" / f"{stamp}_{_slug(a.title or a.url or 'item')}"
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "source.txt").write_text(text, encoding="utf-8")
    (folder / "claims.json").write_text(json.dumps(cands, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(folder)
    print(f"{len(cands)} claim candidates; edit report.json, then: fnbf.py validate / render")
    return 0


def cmd_template(_a) -> int:
    rep = fnbf_schema.new_report("", "")
    rep["claims"].append(fnbf_schema.new_claim("C1", ""))
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0


def cmd_validate(a) -> int:
    errs = fnbf_schema.validate(_load(a.report), final=a.final)
    if errs:
        print(f"INVALID ({len(errs)} problems):")
        for e in errs:
            print(" -", e)
        return 1
    print("valid")
    return 0


def cmd_level(a) -> int:
    rep = _load(a.report)
    errs = fnbf_schema.validate(rep)
    if errs:
        raise CliError(f"{a.report} is not a valid report ({len(errs)} problems; run: fnbf.py validate {a.report}): {errs[0]}")
    lv = fnbf_render.level(rep)
    if a.json:
        print(json.dumps(lv, indent=1))
    else:
        print(f"BULLSHIT LEVEL: {fnbf_render.level_text(lv)}  ({lv['fact_claims']} FACT claims, {lv['unchecked']} unchecked, {lv['unreachable']} unreachable)")
        for p in lv["parts"]:
            print(f"  {p['id']:>5} {p['verdict']:13} weight {p['weight']} points {p['points']} +{p['manipulation_points']} manipulation")
    return 0


def cmd_render(a) -> int:
    rep = _load(a.report)
    errs = fnbf_schema.validate(rep)
    if errs and not a.force:
        print(f"refusing to render an invalid report ({len(errs)} problems; run validate, or --force):", file=sys.stderr)
        for e in errs[:10]:
            print(" -", e, file=sys.stderr)
        return 1
    md = fnbf_render.render_markdown(rep, a.lang)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
        print(a.out)
    else:
        print(md)
    return 0


def cmd_family(a) -> int:
    rep = _load(a.report)
    rep.pop("family", None)   # the block is derived: it is computed from the report without an older copy of itself
    errs = fnbf_schema.validate(rep, final=a.write)
    if errs:
        raise CliError(f"{a.report} is not a {'final ' if a.write else ''}valid report ({len(errs)} problems; run: fnbf.py validate {'--final ' if a.write else ''}{a.report}): {errs[0]}")
    block = fnbf_schema.family_block(rep, version=__version__)
    if a.write:
        rep["family"] = block
        Path(a.report).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"family block written to {a.report} (level {block['level']} / {block['max']}, status {block['status']})")
        return 0
    print(json.dumps(block, ensure_ascii=False, indent=1))
    return 0


def cmd_quote(a) -> int:
    import fnbf_quote
    try:
        plan = fnbf_quote.plan(a.words, a.speaker, a.claimed_source, a.claimed_date)
    except fnbf_quote.QuoteError as exc:
        raise CliError(str(exc)) from None
    print(json.dumps(plan, ensure_ascii=False, indent=1) if a.json else fnbf_quote.render_text(plan))
    return 0


def _store_check(report_path: str, claim_id: str, key: str, check: dict) -> None:
    """Put a check (checks.screenshot, checks.spread) into a claim of a report, keep the report valid, save it (report.md and a stored family block too)."""
    rep = _load(report_path)
    target = next((c for c in rep.get("claims", []) if isinstance(c, dict) and c.get("id") == claim_id), None)
    if target is None:
        raise CliError(f"{report_path} has no claim {claim_id!r}")
    target.setdefault("checks", {})[key] = check
    errs = fnbf_schema.validate(rep)
    if errs:
        raise CliError(f"{report_path} would not be valid with the {key} check ({len(errs)} problems): {errs[0]}")
    _save(report_path, rep)
    print(f"checks.{key} of claim {claim_id} written to {report_path}: {check['status']}", file=sys.stderr)


def cmd_screenshot(a) -> int:
    import fnbf_screenshot
    if a.ocr_text is not None and a.ocr_json:
        raise CliError("give --ocr-text or --ocr-json, not both")
    if a.report and not a.claim:
        raise CliError("--report needs --claim: the id of the claim that the screenshot belongs to")
    try:
        res = fnbf_screenshot.analyze(a.image, claimed_url=a.claimed_url or "", claimed_date=a.claimed_date or "", claimed_handle=a.claimed_handle or "",
                                      ocr_text=a.ocr_text, ocr_json=_load(a.ocr_json) if a.ocr_json else None, use_ocr=not a.no_ocr)
    except fnbf_screenshot.ScreenshotError as exc:
        raise CliError(str(exc)) from None
    if a.report:
        _store_check(a.report, a.claim, "screenshot", res["check"])
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else fnbf_screenshot.render_text(res))
    return 0


def _module_error(exc) -> "CliError":
    return CliError(str(exc))


def _trend_answer(res: dict) -> str:
    """The one-line answer of the trend module (the label, its confidence and the sample), or "" when the module gave no label."""
    data = res.get("data") or {}
    if not data.get("label"):
        return ""
    sample = data.get("sample") or {}
    conf = data.get("pushed_confidence")
    line = f"  answer: {data['label']}" + (f" (confidence {conf:.3f})" if isinstance(conf, (int, float)) and not isinstance(conf, bool) else "")
    line += f", sample of {sample.get('posts', '?')} posts from {sample.get('accounts', '?')} accounts"
    if sample.get("low_sample"):
        line += ", LOW SAMPLE (at most MIXED)"
    return line + "; context for the claim, not a verdict, 0 points"


def _print_module(res: dict, as_json: bool, answer: str = "") -> None:
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return
    print(f"module {res['module']}: {res['status']}")
    if answer:
        print(answer)
    for s in res.get("signals", []):
        print(f"  signal {s['confidence']:.2f} {s['kind']}" + (f" [{s['modality']}]" if s.get("modality") else "") + f": {'; '.join(s['evidence'])[:300]}")
    for ld in res.get("leads", []):
        print(f"  lead: {ld['label']}: {str(ld['url_or_plan'])[:200]} (manual)")
    for x in res.get("limits", []):
        print(f"  limit: {x}")


def cmd_trend(a) -> int:
    import fnbf_modules
    try:
        inputs, notes = fnbf_modules.trend_inputs(fnbf_modules.read_json(a.posts, "the posts file"))
    except fnbf_modules.ModuleInputError as exc:
        raise _module_error(exc) from None
    if a.now:
        inputs["now"] = a.now
    res = fnbf_modules.run_module("trend", inputs, {"release": __version__})
    res["limits"] = [*res.get("limits", []), *notes]
    if a.report:
        if not a.claim:
            raise CliError("--report needs --claim: the id of the claim whose spread this is")
        _store_check(a.report, a.claim, "spread", fnbf_modules.spread_check(res))
    _print_module(res, a.json, _trend_answer(res))
    return 0 if res["status"] in ("OK", "NO_INPUT") else 1


def cmd_deepfake(a) -> int:
    import fnbf_media
    import fnbf_modules
    given = [x for x in (a.report, a.provenance, a.file) if x]
    if len(given) != 1:
        raise CliError("give one of --report REPORT, --provenance FILE or --file MEDIA")
    try:
        if a.file:
            run = fnbf_media.Runner()
            info, notices, ai = fnbf_media.provenance(Path(a.file), fnbf_media.tool_paths(), run)
            raw = {"media": {"file": {"name": Path(a.file).name}, "provenance": info, "ai_signals": ai}}
        else:
            raw = fnbf_modules.read_json(a.report or a.provenance, "the file")
        inputs = fnbf_modules.deepfake_input(raw)
    except fnbf_modules.ModuleInputError as exc:
        raise _module_error(exc) from None
    res = fnbf_modules.run_module("deepfake", inputs, {"release": __version__})
    _print_module(res, a.json)
    return 0


def cmd_guru(a) -> int:
    import fnbf_guru
    import fnbf_modules
    try:
        raw = fnbf_modules.read_json(a.inputs, "the inputs file") if a.inputs else {}
        if not isinstance(raw, dict):
            raise fnbf_modules.ModuleInputError("the inputs file must hold one JSON object")
        if a.text_file:
            raw["text"] = fnbf_modules.read_text(a.text_file, "the text file")
        if a.html_file:
            raw["html"] = fnbf_modules.read_text(a.html_file, "the html file")
        if a.inputs:
            raw.setdefault("base_dir", str(Path(a.inputs).resolve().parent))
        if a.screenshot:
            raw["screenshots"] = [{"file": f, "ocr_text": a.ocr_text, "claimed_date": a.claimed_date} for f in a.screenshot]
        inputs, notes = fnbf_modules.guru_inputs(raw, allow_paths=True)
    except fnbf_modules.ModuleInputError as exc:
        raise _module_error(exc) from None
    res = fnbf_modules.run_module("guru", inputs, fnbf_modules.host_ctx(__version__))
    res["limits"] = [*res.get("limits", []), *notes]
    if a.blocklist_format:
        if res["status"] != "OK":
            raise CliError(f"no block list: the guru module said {res['status']} ({(res.get('limits') or [''])[0]})")
        print(fnbf_guru.blocklist(res, a.blocklist_format), end="")
        return 0
    if a.to_report:
        path = Path(a.to_report)
        rep = _load(a.to_report) if path.is_file() else fnbf_schema.new_report(a.title or "", a.url or "", "post")
        if not path.is_file():
            rep["subject"]["retrieved"] = dt.date.today().isoformat()
        added = fnbf_modules.claims_from_guru(res, rep)
        errs = fnbf_schema.validate(rep)
        if errs:
            raise CliError(f"{a.to_report} would not be valid with the drafted claims ({len(errs)} problems): {errs[0]}")
        if added:
            _save(a.to_report, rep)
        print(f"{len(added)} claim(s) drafted from the guru text added to {a.to_report}" + (f": {', '.join(c['id'] for c in added)}" if added else ""), file=sys.stderr)
    _print_module(res, a.json)
    return 0 if res["status"] in ("OK", "NO_INPUT") else 1


def cmd_check(a) -> int:
    text, media_file = None, None
    if a.file and fnbf_media.is_media_target(file=a.file):
        media_file = a.file
    elif a.file:
        text = _read_file(a.file)
    elif a.text:
        text = a.text
    if not a.url and text is None and media_file is None:
        print("give a public URL, or --text / --file with the article text (or a video / audio file)", file=sys.stderr)
        return 2
    if a.stealth:
        print("note: --stealth is an opt-in placeholder and is not implemented in this release; a plain fetch is used. "
              "It never covers logins, paywalls or CAPTCHAs.", file=sys.stderr)
    out = fnbf_check.run_check(url=a.url, text=text, title=a.title or "", subject_type=a.type, lang=a.lang, home=home(),
                               archive=a.archive, stealth=a.stealth, max_claims=a.max_claims,
                               ignore_robots=a.ignore_robots, evidence=a.evidence,
                               providers=[x for x in (a.providers or "").split(",") if x] or None,
                               media_file=media_file, media=True if a.media else None, transcribe=not a.no_transcribe,
                               ocr=not a.no_ocr, whisper_model=a.whisper_model, max_seconds=a.max_seconds,
                               keep_media=not a.no_keep_media)
    if a.json:
        print(json.dumps({"status": out["status"], "folder": str(out["folder"]), "claims": out["claims"], "types": out["types"],
                          "level": out["level"], "level_text": out["level_text"], "hint": out["hint"]}, ensure_ascii=False))
        return out["exit"]
    print(f"status: {out['status']}" + (f" ({out['block']['kind']}: {out['block']['reason']})" if out["block"] else
                                         (f" ({out['error']})" if out["error"] else "")))
    print(f"title: {out['report']['subject'].get('title') or '-'}")
    print(f"claims: {out['claims']} " + (", ".join(f"{k} {v}" for k, v in sorted(out["types"].items())) if out["types"] else ""))
    if out.get("evidence"):
        ev = out["evidence"]
        print(f"evidence: {ev['with_leads']} of {ev['claims_queried']} queried claims have leads, {ev['with_claimreview']} with ClaimReview; "
              + ", ".join(f"{k} {v}" for k, v in ev["providers"].items() if v != "ok"))
    md = out.get("media") or {}
    if md.get("hints") is not None:
        kinds: dict = {}
        for h in md.get("hints", []):
            kinds[h["kind"]] = kinds.get(h["kind"], 0) + 1
        print(f"media: {md.get('duration') or 0:.1f} s, {len(md.get('keyframes', []))} keyframes, {len(md.get('cuts', []))} cuts, "
              f"{len(md.get('audio_events', []))} audio events, {len(md.get('overlays', []))} inset boxes")
        print("hints: " + (", ".join(f"{k} {v}" for k, v in kinds.items()) or "none") + " (aids for a human, not findings)")
        for n in md.get("notices", []):
            print("notice: " + n, file=sys.stderr)
    print(f"BULLSHIT LEVEL: {out['level_text']}")
    print(f"report: {out['folder'] / 'report.md'}")
    if out["hint"]:
        print(out["hint"], file=sys.stderr)
    return out["exit"]


def _refresh_family(rep: dict) -> None:
    """A stored family block describes the report as it was: after a change it is rewritten when the report is final, else dropped."""
    if "family" in rep:
        rep.pop("family")
        if not fnbf_schema.validate(rep, final=True):
            rep["family"] = fnbf_schema.family_block(rep, version=__version__)


def _save(path, rep, lang="en"):
    _refresh_family(rep)
    Path(path).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    md = Path(path).with_name("report.md") if Path(path).name == "report.json" else Path(path).with_suffix(".md")
    md.write_text(fnbf_render.render_markdown(rep, lang), encoding="utf-8")
    return md


def cmd_evidence(a) -> int:
    rep = _load(a.report)
    log = fnbf_evidence.run_evidence(rep, max_claims=a.max_claims, providers=[x for x in (a.providers or "").split(",") if x] or None)
    md = _save(a.out or a.report, rep, a.lang)
    print(f"claims queried: {log['claims_queried']}, with leads: {log['with_leads']}, with ClaimReview: {log['with_claimreview']}, calls: {log['calls']}, errors: {log['errors']}")
    for k, v in log["providers"].items():
        print(f"  {k:17} {v}")
    print(f"report: {md}")
    return 0


def cmd_ifcn(a) -> int:
    if a.action == "refresh":
        try:
            snap = fnbf_ifcn.refresh(fnbf_check.fnbf_fetch.default_get)
        except fnbf_evidence.ProviderError as e:
            print(f"refresh failed, snapshot unchanged: {e}", file=sys.stderr)
            return 1
        print(f"IFCN snapshot: {snap['count']} signatories, retrieved {snap['retrieved']} from {snap['source_url']}")
        return 0
    if a.action == "lookup":
        print(json.dumps(fnbf_ifcn.lookup(a.value or ""), ensure_ascii=False))
        return 0
    snap = fnbf_ifcn.load()
    if not snap:
        print("no IFCN snapshot; run: fnbf.py ifcn refresh")
        return 1
    print(f"{snap['count']} signatories, retrieved {snap['retrieved']}, source {snap['source_url']}")
    return 0


def cmd_crossexam(a) -> int:
    if a.action == "contract":
        print(json.dumps(fnbf_crossexam.CONTRACT_DOC, ensure_ascii=False, indent=1))
        return 0
    if a.action == "judges":
        st = fnbf_crossexam.judges_status(home=home())
        print(json.dumps(st, ensure_ascii=False, indent=1))
        if st["notice"]:
            print("NOTICE:", st["notice"], file=sys.stderr)
        return 0 if st["mode"] == "two_family" else 3
    rep = _load(a.report)
    if a.action == "prompt":
        other = _load(a.other) if a.other else None
        ids = [x for x in (a.claims or "").split(",") if x] or None
        st = fnbf_crossexam.judges_status(home=home())
        if st["mode"] != "two_family" and st["notice"]:
            print("NOTICE:", st["notice"], file=sys.stderr)
        print(fnbf_crossexam.prompt(rep, a.judge, ids, other, notice=st["notice"] if st["mode"] != "unconfigured" else ""))
        return 0
    if not (a.judge_a and a.judge_b):
        print("merge needs two judge files: crossexam merge report.json a.json b.json", file=sys.stderr)
        return 2
    allow = bool(a.allow_single_family) or fnbf_crossexam.single_family_allowed()
    res = fnbf_crossexam.merge(rep, _load(a.judge_a), _load(a.judge_b), allow_single_family=allow)
    if res["errors"]:
        print("refused:", file=sys.stderr)
        for e in res["errors"][:20]:
            print(" -", e, file=sys.stderr)
        return 1
    errs = fnbf_schema.validate(rep)
    md = _save(a.out or a.report, rep, a.lang)
    s = res["summary"]
    if s.get("mode") == "single_family":
        print(f"NOTICE: {fnbf_crossexam.SINGLE_FAMILY_NOTICE} (both judges are the same model family)")
    print(f"agreed {s['agreed']}, disagreed {s['disagreed']}, single judge {s['single_judge']}; BULLSHIT LEVEL: {fnbf_render.level_text(fnbf_render.level(rep))}")
    if errs:
        print(f"note: {len(errs)} validation problems remain (run validate)")
    print(f"report: {md}")
    return 0


def cmd_attribution(a) -> int:
    res = fnbf_integrations.run_attribution(a.tool, [a.username] + (["--json", "simple"] if a.tool == "maigret" else []),
                                            opt_in=a.opt_in, subject=a.subject or "")
    if not res["ok"]:
        print(f"attribution: {res['status']}: {res.get('hint', '')}", file=sys.stderr)
        return 3
    print(f"output (a lead, untrusted): {res['output']}")
    return 0


def _rest(a) -> list:
    rest = list(a.rest or [])
    return rest[1:] if rest[:1] == ["--"] else rest


def cmd_research(a) -> int:
    import fnbf_deep
    return fnbf_deep.research_main(_rest(a))


def cmd_gate(a) -> int:
    import fnbf_deep
    return fnbf_deep.gate_main(_rest(a))


def cmd_handle(a) -> int:
    import fnbf_deep
    return fnbf_deep.handle_main(_rest(a))


def cmd_read(a) -> int:
    import fnbf_deep
    return fnbf_deep.read_main(_rest(a))


def cmd_mcp(_a) -> int:
    import fnbf_mcp
    fnbf_mcp.serve()
    return 0


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Polish text must not depend on the console code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="fnbf", description="Fake News Bullshit Firewall engine")
    ap.add_argument("--version", action="version", version=f"fnbf {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    pa = sub.add_parser("aibf", help="call the sibling AIBF as an external read-only CLI (signals|fetch|repo|doctor)")
    pa.add_argument("aibf_args", nargs=argparse.REMAINDER)
    pa.set_defaults(fn=cmd_aibf)
    p = sub.add_parser("claims")
    p.add_argument("--text"); p.add_argument("--file"); p.add_argument("--url"); p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_claims)
    p = sub.add_parser("intake")
    p.add_argument("--text"); p.add_argument("--file"); p.add_argument("--url"); p.add_argument("--title")
    p.add_argument("--type", default="article", choices=fnbf_schema.SUBJECT_TYPES)
    p.set_defaults(fn=cmd_intake)
    sub.add_parser("template").set_defaults(fn=cmd_template)
    p = sub.add_parser("validate"); p.add_argument("report"); p.add_argument("--final", action="store_true"); p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("level"); p.add_argument("report"); p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_level)
    p = sub.add_parser("render")
    p.add_argument("report"); p.add_argument("--lang", default="en", choices=sorted(fnbf_render.LABELS))
    p.add_argument("--out"); p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_render)
    p = sub.add_parser("family", help="the bf.verdict/1 block of a report (--write stores it in the report under \"family\")")
    p.add_argument("report"); p.add_argument("--write", action="store_true", help="store the block in the report (a final report only)")
    p.set_defaults(fn=cmd_family)
    p = sub.add_parser("screenshot", help="offline hints for a screenshot of a post, message or page: name, date, counters, metadata; text from --ocr-text or optional OCR")
    p.add_argument("image", help="a PNG, JPEG, WEBP or GIF file (kept on this machine; nothing is uploaded)")
    p.add_argument("--claimed-url", help="the address of the post the screenshot is said to show")
    p.add_argument("--claimed-date", help="the date the post is said to have, YYYY-MM-DD")
    p.add_argument("--claimed-handle", help="the account name the post is said to come from")
    p.add_argument("--ocr-text", help="the text of the screenshot, typed or pasted (replaces OCR)")
    p.add_argument("--ocr-json", help="a stored OCR result (JSON file with a lines list, or the output of the OCR worker)")
    p.add_argument("--no-ocr", action="store_true", help="do not start the OCR child process")
    p.add_argument("--json", action="store_true")
    p.add_argument("--report", help="store the check in checks.screenshot of a claim of this report (needs --claim)")
    p.add_argument("--claim", help="the claim id for --report")
    p.set_defaults(fn=cmd_screenshot)
    p = sub.add_parser("trend", help="is a topic or a post being pushed? from posts you collected from public pages (young accounts, synchronised times, text clones, link concentration); context, 0 points")
    p.add_argument("--posts", required=True, help="a JSON file: a list of posts, or {posts, accounts, now}")
    p.add_argument("--now", help="the time the account ages are counted to (default: the latest post)")
    p.add_argument("--report", help="store the result in checks.spread of a claim of this report (needs --claim)")
    p.add_argument("--claim", help="the claim id for --report")
    p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_trend)
    p = sub.add_parser("deepfake", help="skeleton: the provenance evidence (C2PA, container tags) already read, and SKIPPED for the detectors (not implemented in this release)")
    p.add_argument("--report", help="an FNBF report with a media block (from fnbf.py check of a video or a media file)")
    p.add_argument("--provenance", help="a JSON file with a provenance object")
    p.add_argument("--file", help="a local media file: read its provenance with exiftool and c2patool when they are installed")
    p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_deepfake)
    p = sub.add_parser("guru", help="a course or coach that sells how to make money: evidence from the sales page, funnel, testimonials and screenshots; never a verdict, never financial advice")
    p.add_argument("--inputs", help="a JSON file with the module inputs (text, html, pages, bio, products, links, testimonials, content_items, content_sources, archive)")
    p.add_argument("--text-file", help="the pasted sales page or post as a text file")
    p.add_argument("--html-file", help="the saved sales page as an HTML file (read as text; nothing is run or fetched)")
    p.add_argument("--screenshot", action="append", help="an income screenshot (repeatable); give its text with --ocr-text, or OCR is used when installed")
    p.add_argument("--ocr-text", help="the text of the screenshot(s)"); p.add_argument("--claimed-date", help="the date the screenshot is said to date from, YYYY-MM-DD")
    p.add_argument("--blocklist-format", choices=("txt", "domains", "ublock"), help="print the local block list of the funnel's domains instead of the result (for your own screen; nothing is reported or blocked)")
    p.add_argument("--to-report", help="add the claims the module drafted from the text as UNCHECKED claims of this report (created when missing)")
    p.add_argument("--title"); p.add_argument("--url")
    p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_guru)
    p = sub.add_parser("quote", help="research plan for a QUOTE claim: where the first record of the words is (offline, nothing is searched)")
    qsub = p.add_subparsers(dest="quote_cmd", required=True)
    q = qsub.add_parser("find", help='quote find "<words>" --speaker "<public figure or organisation>" [--claimed-source U] [--claimed-date D]')
    q.add_argument("words", help="the quoted words, as the claim gives them")
    q.add_argument("--speaker", required=True, help="the public figure or organisation the words are credited to (a private person's words stay context only)")
    q.add_argument("--claimed-source", help="the address that carries the quote now (http or https)")
    q.add_argument("--claimed-date", help="the date the quote is said to date from: YYYY, YYYY-MM or YYYY-MM-DD")
    q.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_quote)
    p = sub.add_parser("check")
    p.add_argument("url", nargs="?"); p.add_argument("--text"); p.add_argument("--file"); p.add_argument("--title")
    p.add_argument("--type", default="article", choices=fnbf_schema.SUBJECT_TYPES)
    p.add_argument("--lang", default="en", choices=sorted(fnbf_render.LABELS))
    p.add_argument("--archive", action="store_true", help="allow a read-only web-archive capture when the page is gone or down")
    p.add_argument("--ignore-robots", action="store_true", help="opt-in: do not consult robots.txt (default: respect it)")
    p.add_argument("--stealth", action="store_true", help="opt-in placeholder, not implemented; never covers logins, paywalls or CAPTCHAs")
    p.add_argument("--max-claims", type=int, default=20); p.add_argument("--json", action="store_true")
    p.add_argument("--evidence", action="store_true", help="Phase 2: query the search providers for leads (network)")
    p.add_argument("--providers", help="comma list, default: all configured (see doctor)")
    p.add_argument("--media", action="store_true", help="Phase 3: treat the URL as a video page (auto for known video sites and media files)")
    p.add_argument("--no-transcribe", action="store_true", help="media: skip speech-to-text")
    p.add_argument("--no-ocr", action="store_true", help="media: skip OCR of keyframes")
    p.add_argument("--whisper-model", help="media: faster-whisper model from the local cache (default small or FNBF_WHISPER_MODEL)")
    p.add_argument("--max-seconds", type=int, help="media: analyse at most this many seconds (default 1800)")
    p.add_argument("--no-keep-media", action="store_true", help="media: delete the downloaded video after the analysis (default: keep it as evidence, with sha256)")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("evidence", help="add leads from search providers to a report")
    p.add_argument("report"); p.add_argument("--providers"); p.add_argument("--max-claims", type=int, default=8)
    p.add_argument("--out"); p.add_argument("--lang", default="en", choices=sorted(fnbf_render.LABELS)); p.set_defaults(fn=cmd_evidence)
    p = sub.add_parser("ifcn", help="IFCN signatories snapshot: info | lookup <domain> | refresh")
    p.add_argument("action", choices=("info", "lookup", "refresh")); p.add_argument("value", nargs="?"); p.set_defaults(fn=cmd_ifcn)
    p = sub.add_parser("crossexam", help="two-judge cross-examination: contract | prompt | merge")
    p.add_argument("action", choices=("contract", "judges", "prompt", "merge")); p.add_argument("report", nargs="?")
    p.add_argument("judge_a", nargs="?"); p.add_argument("judge_b", nargs="?")
    p.add_argument("--judge", default="A"); p.add_argument("--claims"); p.add_argument("--other"); p.add_argument("--out")
    p.add_argument("--allow-single-family", action="store_true", dest="allow_single_family", help="merge two same-family judges, labelled 'single-family check, lower confidence'")
    p.add_argument("--lang", default="en", choices=sorted(fnbf_render.LABELS)); p.set_defaults(fn=cmd_crossexam)
    p = sub.add_parser("attribution", help="opt-in: check ONE public account of a public figure or organisation (maigret)")
    p.add_argument("tool", choices=("maigret", "osinthunter")); p.add_argument("username")
    p.add_argument("--opt-in", action="store_true", dest="opt_in"); p.add_argument("--subject"); p.set_defaults(fn=cmd_attribution)
    for name, fn, text in (
            ("research", cmd_research, "deep research on a run folder: init | from-report | plan | results | search | fetch | read | evidence | attach | gaps | next-round | stop | status (docs/research.md)"),
            ("gate", cmd_gate, "answer gate: check a finished report against a run folder (--strict removes failing sentences) | judge-pack"),
            ("handle", cmd_handle, "opt-in, ONE name, on request only: does an account with this exact name exist on a named public site (docs/handles.md)"),
            ("read", cmd_read, "public readers (web, feed, github, wikipedia, wikidata, hackernews, bluesky, mastodon, doi, archive, youtube) in one envelope (docs/readers.md)")):
        p = sub.add_parser(name, help=text)
        p.add_argument("rest", nargs=argparse.REMAINDER, help="the arguments of the command; `fnbf.py %s --help` lists them" % name)
        p.set_defaults(fn=fn)
    sub.add_parser("mcp").set_defaults(fn=cmd_mcp)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, MemoryError, OverflowError) as exc:
        if os.environ.get("FNBF_DEBUG"):
            raise
        print(f"error: the input could not be processed ({type(exc).__name__}: {str(exc)[:160]}). "
              "Set FNBF_DEBUG=1 for the traceback.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
