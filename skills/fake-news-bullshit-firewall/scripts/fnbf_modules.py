"""fnbf_modules - the FNBF side of the shared modules guru, trend and deepfake (docs/modules.md, docs/shared-rules.md).

The three modules are one code for the whole Bullshit Firewall family, copied here with the prefix `fnbf_` (fnbf_guru*.py, fnbf_trend.py,
fnbf_deepfake.py) and never edited in this repository; a fix is made in the shared source first. This file is what only FNBF has:

  * `run_module`   one door for all three, with the family module result format and no crash (a failing module is a FAILED result with a note);
  * bounded, typed inputs for the command line and for MCP (a count and a length limit on everything, no path from MCP);
  * `spread_check` turns a trend result into `checks.spread` of a claim: context only, 0 points in the level;
  * `deepfake_input` takes the provenance evidence that the media step of FNBF already read;
  * `host_ctx` hands the module its host tools (OCR child process, exiftool) as functions, only when they are installed;
  * `claims_from_guru` turns the claim drafts of the guru module into ordinary UNCHECKED claims of a report: what a guru says about health, money,
    politics or events goes through the usual FNBF verification, and the guru signals themselves are not part of the BULLSHIT LEVEL.

No module logs in, buys, clicks, submits a form or touches the network; this file does not either. Everything here is offline.
"""
from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import fnbf_schema

MODULES = ("guru", "trend", "deepfake")
RESULT_KEYS = ("module", "status", "signals", "leads", "limits")
STATUSES = ("OK", "SKIPPED", "BLOCKED_BY_SITE", "NO_INPUT", "FAILED")
MAX_JSON_BYTES = 10_000_000
MAX_POSTS = 1000          # the clone check compares every pair of posts
MAX_ITEMS = 500
MAX_TEXT = 200_000        # characters in one text field
MAX_POST_TEXT = 2000
MAX_LINKS = 20
MAX_CLAIMS_ADDED = 25
GURU_LISTS = ("pages", "archive", "content_items", "content_sources", "testimonials", "products", "links")
GURU_TEXTS = ("text", "html", "bio", "location")
POST_KEYS = ("id", "platform", "handle", "time", "text", "links", "account_age_days", "account_created", "paid", "url")
ACCOUNT_KEYS = ("handle", "age_days", "created")
PATH_KEYS = ("photo", "file", "compare", "base_dir", "screenshots")   # keys that name a file on this machine: never taken from MCP


class ModuleInputError(ValueError):
    """A problem with the input of a module: one clear line for the user."""


def load(name: str):
    if name not in MODULES:
        raise ModuleInputError(f"unknown module {name!r}; the modules are {', '.join(MODULES)}")
    return importlib.import_module(f"fnbf_{name}")


def run_module(name: str, inputs, ctx=None) -> dict:
    """The result of a module in the family format {module, status, signals, leads, limits, data}. A module that raises gives a FAILED result."""
    mod = load(name)
    try:
        res = mod.run(inputs, ctx)
    except Exception as exc:  # noqa: BLE001 - a module is a helper: its failure is a note in the result, never a crash of the command
        return {"module": name, "status": "FAILED", "signals": [], "leads": [], "data": {},
                "limits": [f"the {name} module failed ({type(exc).__name__}: {str(exc)[:160]}); nothing was concluded"]}
    if not isinstance(res, dict) or any(k not in res for k in RESULT_KEYS) or res.get("status") not in STATUSES or res.get("module") != name:
        return {"module": name, "status": "FAILED", "signals": [], "leads": [], "data": {},
                "limits": [f"the {name} module returned an answer that is not in the family module format"]}
    res.setdefault("data", {})
    return res


# --------------------------------------------------------------------------- input: files and bounds

def read_json(path, what: str = "the file"):
    """JSON from a file the user named (command line only): a regular file of at most MAX_JSON_BYTES."""
    p = Path(path)
    try:
        if not p.is_file():
            raise ModuleInputError(f"{what} {p.name} is not a regular file")
        if p.stat().st_size > MAX_JSON_BYTES:
            raise ModuleInputError(f"{what} {p.name} is larger than {MAX_JSON_BYTES // 1_000_000} MB")
        return json.loads(p.read_text(encoding="utf-8"))
    except ModuleInputError:
        raise
    except OSError as exc:
        raise ModuleInputError(f"cannot read {p.name}: {exc.strerror or type(exc).__name__}") from None
    except (ValueError, RecursionError) as exc:
        raise ModuleInputError(f"{p.name} is not valid JSON ({str(exc)[:80]})") from None


def read_text(path, what: str = "the file") -> str:
    p = Path(path)
    try:
        if not p.is_file():
            raise ModuleInputError(f"{what} {p.name} is not a regular file")
        if p.stat().st_size > MAX_JSON_BYTES:
            raise ModuleInputError(f"{what} {p.name} is larger than {MAX_JSON_BYTES // 1_000_000} MB")
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ModuleInputError(f"cannot read {p.name}: {exc.strerror or type(exc).__name__}") from None


def _scalar(v):
    return v if v is None or isinstance(v, (bool, int, float)) else (v[:MAX_TEXT] if isinstance(v, str) else None)


def _item(d: dict, drop: tuple, notes: list, where: str) -> dict:
    out = {}
    for k, v in d.items():
        if not isinstance(k, str) or k in drop:
            continue
        if isinstance(v, str) and len(v) > MAX_TEXT:
            notes.append(f"{where}.{k} was cut to {MAX_TEXT} characters")
        s = _scalar(v)
        if s is not None or v is None:
            out[k] = s
    return out


def trend_inputs(raw) -> tuple[dict, list]:
    """Typed, bounded inputs of the trend module from {"posts": [...], "accounts": [...], "now": ...} or from a bare list of posts."""
    if isinstance(raw, list):
        raw = {"posts": raw}
    if not isinstance(raw, dict):
        raise ModuleInputError("the posts must be a JSON list of posts, or an object with a posts list")
    posts = raw.get("posts")
    if not isinstance(posts, list) or not all(isinstance(p, dict) for p in posts):
        raise ModuleInputError("posts must be a list of objects: id, platform, handle, time (ISO 8601), text, links, account_age_days")
    if len(posts) > MAX_POSTS:
        raise ModuleInputError(f"give at most {MAX_POSTS} posts: the clone check compares every pair; take the first posts of the topic or a sample")
    notes: list = []
    clean = []
    for i, p in enumerate(posts):
        q = {k: p[k] for k in POST_KEYS if k in p and k not in ("links", "text") and (p[k] is None or isinstance(p[k], (str, bool, int, float)))}
        for k in ("id", "platform", "handle", "time", "account_created", "url"):
            if isinstance(q.get(k), str):
                q[k] = q[k][:300]
        text = p.get("text")
        if isinstance(text, str):
            q["text"] = text[:MAX_POST_TEXT]
            if len(text) > MAX_POST_TEXT:
                notes.append(f"posts[{i}].text was cut to {MAX_POST_TEXT} characters")
        links = p.get("links")
        if isinstance(links, list):
            q["links"] = [str(x)[:500] for x in links[:MAX_LINKS] if isinstance(x, str)]
        clean.append(q)
    out: dict = {"posts": clean}
    accounts = raw.get("accounts")
    if isinstance(accounts, list):
        out["accounts"] = [{k: a[k] for k in ACCOUNT_KEYS if k in a and (a[k] is None or isinstance(a[k], (str, int, float)))}
                           for a in accounts[:MAX_POSTS] if isinstance(a, dict)]
    if isinstance(raw.get("now"), str):
        out["now"] = raw["now"][:40]
    return out, notes


def guru_inputs(raw, *, allow_paths: bool = False) -> tuple[dict, list]:
    """Typed, bounded inputs of the guru module. Keys that name a file on this machine (photo, file, compare, base_dir, screenshots)
    are kept only when allow_paths is true (the command line, for files the user named); MCP never takes a path."""
    if not isinstance(raw, dict):
        raise ModuleInputError("the guru inputs must be a JSON object (text, html, pages, bio, products, links, testimonials, content_items, ...)")
    notes: list = []
    out: dict = {}
    drop = () if allow_paths else PATH_KEYS
    for k in GURU_TEXTS:
        if isinstance(raw.get(k), str):
            out[k] = raw[k][:MAX_TEXT]
            if len(raw[k]) > MAX_TEXT:
                notes.append(f"{k} was cut to {MAX_TEXT} characters")
    for k in GURU_LISTS:
        v = raw.get(k)
        if v is None:
            continue
        if not isinstance(v, list):
            raise ModuleInputError(f"{k} must be a list")
        if len(v) > MAX_ITEMS:
            notes.append(f"{k}: only the first {MAX_ITEMS} of {len(v)} entries were read")
        out[k] = [(_item(x, drop, notes, f"{k}[{i}]") if isinstance(x, dict) else (x[:500] if isinstance(x, str) else None))
                  for i, x in enumerate(v[:MAX_ITEMS])]
        out[k] = [x for x in out[k] if x is not None]
    if allow_paths:
        for k in ("base_dir", "screenshots"):
            if k in raw:
                out[k] = raw[k]
    return out, notes


def deepfake_input(raw) -> dict:
    """The provenance evidence that FNBF's media step already read: from a report (media.provenance, media.ai_signals, media.file), or from an
    object that already has the module's shape ({"provenance": {...}}). Nothing is read from a file here."""
    if not isinstance(raw, dict):
        raise ModuleInputError("give an FNBF report (JSON object with a media block) or an object with a provenance block")
    if isinstance(raw.get("provenance"), (dict, list)) and "media" not in raw:
        return {"provenance": raw["provenance"]}
    media = raw.get("media")
    if not isinstance(media, dict):
        return {"provenance": None}
    prov = media.get("provenance") if isinstance(media.get("provenance"), dict) else {}
    exif = prov.get("exiftool") if isinstance(prov.get("exiftool"), dict) else {}
    one = {"file": str(((media.get("file") or {}).get("name")) or media.get("source") or "")[:200], "kind": "media",
           "exif_status": "read" if exif and "error" not in exif else ("error" if exif else "not read"),
           "c2pa": prov.get("c2pa"), "ai_signals": [s for s in media.get("ai_signals") or [] if isinstance(s, dict)],
           "notes": [f"{k}: {str(v)[:120]}" for k, v in list(exif.items())[:12]]}
    return {"provenance": one}


# --------------------------------------------------------------------------- the spread check (TBF) of a claim

SPREAD_STATUS = {"ORGANIC_LIKELY": "PASS", "MIXED": "PARTIAL", "PUSHED_LIKELY": "FAIL"}


def spread_check(result: dict) -> dict:
    """checks.spread of a claim from a trend result. The status says how the spread check came out (PASS organic, PARTIAL mixed or a low sample,
    FAIL pushed), nothing about whether the claim is true: it is context and adds 0 points to the BULLSHIT LEVEL."""
    d = result.get("data") or {}
    if result.get("status") != "OK" or d.get("label") not in fnbf_schema.SPREAD_BANDS:
        return {"status": "NOT_RUN", "note": (result.get("limits") or ["the trend module did not run"])[0]}
    sample = d.get("sample") or {}
    band = d["label"]
    status = SPREAD_STATUS[band]
    if sample.get("low_sample") and status == "PASS":
        status = "PARTIAL"
    return {"status": status,
            "note": f"{band} from {sample.get('posts')} posts and {sample.get('accounts')} accounts"
                    + (" (low sample)" if sample.get("low_sample") else "") + ": context for the claim, not a verdict; 0 points",
            "band": band, "confidence": d.get("pushed_confidence"), "sample": sample, "metrics": d.get("metrics") or {},
            "signals": [{k: s.get(k) for k in ("id", "kind", "confidence", "modality", "evidence", "note")} for s in result.get("signals") or []],
            "likely_source": d.get("likely_source"), "limits": result.get("limits") or []}


# --------------------------------------------------------------------------- guru claims into a report

def claims_from_guru(result: dict, report: dict, *, limit: int = MAX_CLAIMS_ADDED) -> list:
    """Ordinary UNCHECKED FACT claims (ids G1, G2, ...) for the promises the guru module drafted from the text; added to `report` and returned.
    They are candidates: the analyst checks each one (SKILL.md), and the guru signals are not part of the level."""
    drafts = [x for x in ((result.get("data") or {}).get("claim_drafts") or []) if isinstance(x, dict) and str(x.get("text") or "").strip()]
    used = {c.get("id") for c in report.get("claims", []) if isinstance(c, dict)}
    known = {" ".join(str(c.get("text") or "").lower().split()) for c in report.get("claims", []) if isinstance(c, dict)}
    added, n = [], 0
    for d in drafts[:limit]:
        key = " ".join(str(d["text"]).lower().split())
        if key in known:           # the same promise is not added twice (a second run, or a claim the analyst already wrote)
            continue
        known.add(key)
        n += 1
        while f"G{n}" in used:
            n += 1
        c = fnbf_schema.new_claim(f"G{n}", str(d["text"])[:1000], "FACT")
        c["location"] = str(d.get("location") or "")[:200]
        c["extraction"] = {"source": "guru module", "category": str(d.get("category") or ""), "reasons": ["a promise drafted by the guru module"]}
        used.add(c["id"])
        report.setdefault("claims", []).append(c)
        added.append(c)
    if added:
        lim = report.setdefault("limitations", [])
        lim.append(f"{len(added)} claim(s) (ids G...) were drafted by the guru module from the text: they are unverified candidates until each one is checked.")
    return added


# --------------------------------------------------------------------------- host tools for the modules (optional)

def host_ctx(version: str, runner=None, env=None) -> dict:
    """ctx for the modules: the release name, and OCR and exiftool as functions when they are installed (a missing tool is simply not in ctx,
    so the module says so in its limits). The OCR runs in a child process on a temporary copy; nothing leaves the machine."""
    import fnbf_media
    import fnbf_screenshot
    ctx: dict = {"release": version}
    tools = fnbf_media.tool_paths(env=env)
    run = runner or fnbf_media.Runner(env=env)
    if (tools.get("rapidocr") or {}).get("found"):
        def ocr(path):
            lines, note = fnbf_screenshot.ocr_with_worker(path, runner=run, env=env)
            return {"status": "OK", "backend": "rapidocr", "text": "\n".join(lines), "words": []} if lines else {"status": "FAILED", "note": note or "no text found"}
        ctx["ocr"] = ocr
    ex = tools.get("exiftool") or {}
    if ex.get("found") and ex.get("path"):
        keep = re.compile(r"date|software|encoder|make|model|creator|history|producer|comment|title", re.I)
        skip = re.compile(r"gps|location", re.I)

        def exiftool(path):
            r = run([ex["path"], "-config", "", "-j", "-G1", "-a", "-s", str(path)], timeout=120)
            try:
                meta = (json.loads(r["out"]) or [{}])[0]
            except (ValueError, IndexError):
                return {"status": "FAILED", "note": "exiftool gave no readable output"}
            return {"status": "OK", **{k: str(v)[:160] for k, v in meta.items() if keep.search(k) and not skip.search(k)}}
        ctx["exiftool"] = exiftool
    return ctx


def doctor_lines(env=None) -> list:
    """Lines for `fnbf.py doctor`: each module, whether it needs anything, and which optional tool it would use."""
    import fnbf_media
    tools = fnbf_media.tool_paths(env=env)

    def have(n):
        return "found" if (tools.get(n) or {}).get("found") else "not installed (optional)"
    out = ["modules (offline, standard library only):",
           "  quote find       the plan for a QUOTE claim; needs nothing",
           f"  screenshot       hints for a screenshot; OCR via rapidocr: {have('rapidocr')}; otherwise --ocr-text",
           "  trend            spread of a topic from posts you collected; needs nothing",
           f"  guru             sales-page and course evidence; OCR (rapidocr): {have('rapidocr')}; exiftool: {have('exiftool')}",
           f"  deepfake         skeleton: provenance already read, detectors not implemented; c2patool: {have('c2patool')}; exiftool: {have('exiftool')}"]
    for name in MODULES:
        try:
            load(name)
        except ImportError as exc:
            out.append(f"  {name}: cannot be imported ({exc})")
    return out
