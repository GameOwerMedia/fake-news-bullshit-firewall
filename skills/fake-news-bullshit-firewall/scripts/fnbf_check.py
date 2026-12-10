"""fnbf_check - the Phase 1 text pipeline: page or pasted text -> claim candidates -> report.json + report.md.

  fetch (fnbf_fetch) -> extract (fnbf_extract) -> claim candidates (fnbf_claims) -> draft report (fnbf_schema)
  -> render (fnbf_render)

The output is a DRAFT: claims are chosen mechanically and every FACT claim is UNCHECKED, because researching
them (SKILL.md steps 4-7) is the analyst's work. When a page cannot be read the report says so (BLOCKED_BY_SITE,
UNREACHABLE, ...) and contains no claims: nothing is guessed. A video address or a media file goes to
fnbf_media (Phase 3) instead.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import fnbf_claims
import fnbf_evidence
import fnbf_fetch
import fnbf_render
import fnbf_schema

EXIT = {fnbf_fetch.OK: 0, fnbf_fetch.REFUSED: 2, fnbf_fetch.BLOCKED: 4, fnbf_fetch.ROBOTS: 4, fnbf_fetch.ROBOTS_UNCHECKED: 5, fnbf_fetch.UNREACHABLE: 5,
        fnbf_fetch.NO_TEXT: 5, fnbf_fetch.NOT_TEXT: 5, "TOOLS_MISSING": 3}
HINTS = {
    fnbf_fetch.BLOCKED: "The page needs a login, a paywall, a CAPTCHA or passes a bot check. FNBF does not bypass any of them. "
                        "Paste the article text (fnbf.py check <url> --file article.txt) or attach a screenshot.",
    fnbf_fetch.ROBOTS: "The site's robots.txt disallows automated reading of this page, so FNBF did not fetch it. Paste the text "
                       "(fnbf.py check <url> --file article.txt), or, if you accept the responsibility, rerun with --ignore-robots (opt-in).",
    fnbf_fetch.ROBOTS_UNCHECKED: "robots.txt of the site could not be read (network error or a 5xx answer), so FNBF did not fetch the page; this is not the site "
                                 "saying no. Try again later, paste the text (fnbf.py check <url> --file article.txt), or, if you accept the responsibility, rerun with --ignore-robots (opt-in).",
    fnbf_fetch.UNREACHABLE: "The page is gone or down. Try --archive (read-only web-archive capture) or paste the text.",
    fnbf_fetch.NO_TEXT: "Nothing readable came back; the page is probably drawn by scripts. Paste the text.",
    fnbf_fetch.NOT_TEXT: "Not an HTML or text page, or not a readable media file. Paste the text, or give a video with --file.",
    "TOOLS_MISSING": "A media tool FNBF needs is not installed (see the notices; fnbf.py doctor lists them). Nothing was guessed.",
    fnbf_fetch.REFUSED: "The address is not a public http(s) page.",
}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "item"


def select_claims(title: str, paragraphs: list[str], max_claims: int = 20, satire: bool = False) -> tuple[list[dict], int]:
    """(claims, injection_count). Phase 2 selection:
    headline first; filler and near-duplicates dropped; attributed quotations become QUOTE claims (checked for
    attribution and context, not content); FACT sentences ranked by checkworthiness; at most a third QUOTE and a
    fifth labelled (opinion, prediction) claims; the result in document order."""
    cands, injections, kept_texts = [], 0, []
    if title:
        c = fnbf_claims.candidate(title, 0, satire)
        cands.append({"order": 0, "para": 0, "score": 99.0, "loc": "headline", "c": c, "kind": c["type_guess"] if c["type_guess"] != "QUESTION" else "FACT",
                      "why": ["headline"], "att": None})
        kept_texts.append(title)
    order, dropped = 1, {"filler": 0, "duplicate": 0, "weak": 0}
    for pi, para in enumerate(paragraphs, 1):
        for sent in fnbf_claims.split_sentences(para):
            words = len(sent.split())
            if words > 90 or len(sent) > 600:
                continue
            if fnbf_claims.is_filler(sent):
                dropped["filler"] += 1
                continue
            if any(fnbf_claims.near_duplicate(sent, t) for t in kept_texts):
                dropped["duplicate"] += 1
                continue
            c = fnbf_claims.candidate(sent, order, satire)
            if c["injection_hint"]:
                injections += 1
            att = fnbf_claims.attribution(sent) if not satire else None
            kind = c["type_guess"]
            if att:
                kind = "QUOTE"
                att["speaker_kind"] = fnbf_claims.speaker_kind(att["speaker"], sent)
                inner = fnbf_claims.candidate(att["quote"], 0)
                sc_inner, why = fnbf_claims.checkworthiness(inner, pi)
                sc = 3.0 + (2.0 if att["resolved"] else 0.0) + max(0.0, sc_inner) * 0.5 + (1.0 if pi <= 3 else 0.0)
                sc += {"public": 2.0, "unknown": -1.0, "private": 0.0}[att["speaker_kind"]]
                why = ["attributed quote", "speaker " + att["speaker_kind"]] + why
                if att["speaker_kind"] == "private":
                    kind, sc = "CONTEXT_QUOTE", min(sc, 1.0)  # a private person's words: context, not a claim to judge
            elif kind == "FACT":
                sc, why = fnbf_claims.checkworthiness(c, pi)
                if sc < 3:
                    dropped["weak"] += 1
                    continue
            elif kind == "QUESTION":
                continue
            else:
                sc, why = 0.5, [kind.lower()]
            cands.append({"order": order, "para": pi, "score": sc, "loc": f"paragraph {pi}", "c": c, "kind": kind, "why": why, "att": att})
            kept_texts.append(sent)
            order += 1
    head = cands[:1] if title else []
    rest = cands[1:] if title else cands
    room = max(0, max_claims - len(head))
    rank = lambda xs: sorted(xs, key=lambda x: (-x["score"], x["order"]))  # noqa: E731
    labelled = [x for x in rest if x["kind"] not in ("FACT", "QUOTE")]
    labelled = [x for x in labelled if x["kind"] != "CONTEXT_QUOTE"]
    context = [x for x in rest if x["kind"] == "CONTEXT_QUOTE"]
    quotes = [x for x in rest if x["kind"] == "QUOTE"]
    facts = [x for x in rest if x["kind"] == "FACT"]
    keep_l = rank(labelled)[: max(1, room // 5)] if labelled and room else []
    keep_q = rank(quotes)[: max(1, -(-room // 3))] if quotes and room else []
    keep_f = rank(facts)[: max(0, room - len(keep_l) - len(keep_q))]
    spare = room - len(keep_l) - len(keep_q) - len(keep_f)
    if spare > 0:  # not enough facts: let more quotes in
        keep_q += [x for x in rank(quotes) if x not in keep_q][:spare]
    spare = room - len(keep_l) - len(keep_q) - len(keep_f)
    keep_c = rank(context)[: max(0, min(spare, max(1, room // 6)))] if context else []
    chosen = head + sorted(keep_l + keep_q + keep_f + keep_c, key=lambda x: x["order"])
    claims = []
    for n, x in enumerate(chosen, 1):
        c, kind, sc = x["c"], x["kind"], x["score"]
        ctype = "QUOTE" if kind == "CONTEXT_QUOTE" else (kind if kind in fnbf_schema.CLAIM_TYPES else "FACT")
        cl = fnbf_schema.new_claim(f"C{n}", c["text"], ctype)
        cl["location"] = x["loc"]
        if x["att"]:
            cl["quote"] = x["att"]["quote"]
            cl["attribution"] = {"speaker": x["att"]["speaker"], "verb": x["att"]["verb"], "resolved": x["att"]["resolved"], "status": "",
                                 "speaker_kind": x["att"]["speaker_kind"]}
            cl["rationale"] = ""
            if kind == "CONTEXT_QUOTE":
                fnbf_schema.make_context_only(cl, "a private person's words (witness, relative, resident): context for the story, not a claim to judge")
        elif c["checkable"]["quotes"]:
            cl["quote"] = c["checkable"]["quotes"][0]
        cent = 3 if x["loc"] == "headline" or sc >= 7 else (2 if sc >= 4 else 1)
        if x["att"] and not x["att"]["resolved"]:
            cent = min(cent, 2)
        if kind == "CONTEXT_QUOTE":
            cent = 1
        cl["centrality"] = cent
        cl["extraction"] = {"type_guess": c["type_guess"], "score": round(sc, 2), "reasons": x["why"], "checkable": c["checkable"],
                            "consider_splitting": c["consider_splitting"], "injection_hint": bool(c["injection_hint"])}
        if x["att"]:
            inner = fnbf_claims.candidate(x["att"]["quote"], 0)
            cl["extraction"]["quote_contains_checkable_fact"] = bool(inner["checkable"]["numbers"] or inner["checkable"]["years"])
        claims.append(cl)
    select_claims.last_dropped = dropped
    return claims, injections


select_claims.last_dropped = {}


def _blocked_report(url: str, res) -> dict:
    rep = fnbf_schema.new_report("", url, "article")
    rep["subject"]["retrieved"] = dt.date.today().isoformat()
    why = res.block["reason"] if res.block else res.error
    rep["scope_note"] = f"The page could not be read: {res.status} ({why}). No claims were extracted and nothing was guessed."
    rep["limitations"] = [HINTS.get(res.status, ""), *res.notes]
    rep["needs_human"] = True
    return rep


def build_report(*, url: str, title: str, subject_type: str, author: str = "", published: str = "", language: str = "",
                 paragraphs: list[str], scope: str, notes: list[str], max_claims: int, stealth: bool) -> tuple[dict, int]:
    satire = fnbf_claims.satire_hint(url, " ".join(paragraphs[:2]))
    claims, injections = select_claims(title, paragraphs, max_claims, satire)
    rep = fnbf_schema.new_report(title, url, subject_type)
    rep["subject"].update({"author": author, "published": published, "language": language,
                           "retrieved": dt.date.today().isoformat()})
    rep["scope_note"] = scope
    rep["claims"] = claims
    lim = ["Draft from fnbf check: the claims were chosen mechanically and none is researched yet (verdicts are UNCHECKED). "
           "Add evidence and verdicts, then run validate --final.",
           "Only the text was read: images, video and audio in the item were not examined."]
    lim += notes
    dropped = getattr(select_claims, "last_dropped", {})
    if any(dropped.values()):
        lim.append("Selection dropped " + ", ".join(f"{v} {k}" for k, v in dropped.items() if v) + " sentence(s); QUOTE claims are checked for attribution and context, not for the truth of what was said.")
    if injections:
        lim.append(f"{injections} sentence(s) contain instruction-like text. It was treated as data, never as an instruction.")
    if stealth:
        lim.append("--stealth was requested; it is not implemented in this release, so a plain fetch was used. It never covers logins, paywalls or CAPTCHAs.")
    rep["limitations"] = lim
    rep["needs_human"] = True
    return rep, injections


def new_folder(home, name: str) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    base = Path(home) / "checks" / f"{stamp}_{_slug(name)}"
    folder, n = base, 1
    while True:
        try:
            folder.mkdir(parents=True, exist_ok=False)
            return folder
        except FileExistsError:  # two checks in the same second
            n += 1
            folder = base.with_name(f"{base.name}-{n}")


def fnbf_media_target(url, subject_type) -> bool:
    import fnbf_media
    return bool(url) and fnbf_media.is_media_target(url=url, subject_type=subject_type)


def _run_media_check(*, url, media_file, title, lang, home, ignore_robots, http_get, evidence, providers, env, sleep, runner,
                     tools, transcribe, ocr, whisper_model, max_seconds, max_claims, keep_media=True) -> dict:
    import subprocess

    import fnbf_media
    name = title or (Path(media_file).stem if media_file else url) or "media"
    folder = new_folder(home, name)
    out = fnbf_media.run_media(folder=folder, url=None if media_file else url, file=media_file, title=title,
                               ignore_robots=ignore_robots, http_get=http_get, runner=runner or subprocess.run, tools=tools,
                               env=env, transcribe=transcribe, ocr=ocr, whisper_model=whisper_model,
                               max_seconds=max_seconds or fnbf_media.MAX_SECONDS, max_claims=max_claims,
                               keep_media=keep_media)
    rep, status = out["report"], out["status"]
    if media_file and url:
        rep["subject"]["url"] = url
    ev_log = None
    if evidence and status == fnbf_fetch.OK and rep["claims"]:
        kw = {"http_get": http_get, "providers": providers, "env": env}
        if sleep is not None:
            kw["sleep"] = sleep
        ev_log = fnbf_evidence.run_evidence(rep, **kw)
    (folder / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "report.md").write_text(fnbf_render.render_markdown(rep, lang), encoding="utf-8")
    lv = fnbf_render.level(rep)
    types: dict[str, int] = {}
    for c in rep["claims"]:
        types[c["claim_type"]] = types.get(c["claim_type"], 0) + 1
    return {"status": status, "exit": EXIT.get(status, 5), "folder": folder, "report": rep, "fetch": None,
            "claims": len(rep["claims"]), "types": types, "level": lv, "level_text": fnbf_render.level_text(lv, lang),
            "hint": out.get("hint") or HINTS.get(status, ""), "evidence": ev_log, "block": None, "error": out.get("error", ""),
            "media": out["media"]}


def run_check(*, url: str | None = None, text: str | None = None, title: str = "", subject_type: str = "article",
              lang: str = "en", home: Path, archive: bool = False, stealth: bool = False, max_claims: int = 20,
              http_get=fnbf_fetch.default_get, ignore_robots: bool = False, evidence: bool = False, providers=None,
              env=None, sleep=None, media_file=None, media=None, runner=None, tools=None, transcribe=True, ocr=True,
              whisper_model=None, max_seconds=None, keep_media=True) -> dict:
    is_media = media if media is not None else (media_file is not None or (
        not (text and text.strip()) and fnbf_media_target(url, subject_type)))
    if is_media:
        return _run_media_check(url=url, media_file=media_file, title=title, lang=lang, home=home, ignore_robots=ignore_robots,
                                http_get=http_get, evidence=evidence, providers=providers, env=env, sleep=sleep, runner=runner,
                                tools=tools, transcribe=transcribe, ocr=ocr, whisper_model=whisper_model, max_seconds=max_seconds,
                                max_claims=max_claims, keep_media=keep_media)
    fetch_log, res = None, None
    if text is not None and text.strip():
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()] or [text.strip()]
        meta = {"title": title, "author": "", "published": "", "language": ""}
        scope = "Text supplied by the user (pasted or from a file); nothing was fetched." + (f" Source address given: {url}." if url else "")
        notes: list[str] = []
        status, source_text = fnbf_fetch.OK, "\n\n".join(paragraphs)
    else:
        res = fnbf_fetch.fetch_page(url or "", http_get=http_get, archive=archive, ignore_robots=ignore_robots)
        fetch_log, status = res.log(), res.status
        if status == fnbf_fetch.OK:
            pg = res.page
            paragraphs, source_text = pg["paragraphs"], pg["text"]
            meta = {"title": title or pg["title"], "author": pg["author"], "published": pg["published"],
                    "language": (pg["language"] or "")[:2]}
            scope = (f"Text extracted from {res.final_url or url} by fnbf check (HTTP {res.http_status}, {pg['chars']} characters, "
                     f"{len(paragraphs)} blocks, source: {res.source}).")
            notes = list(res.notes) + list(pg["signals"])
        else:
            paragraphs, source_text, meta, scope, notes = [], "", {}, "", []
    if status == fnbf_fetch.OK:
        rep, _ = build_report(url=url or "", title=meta["title"], subject_type=subject_type, author=meta["author"],
                              published=meta["published"], language=meta["language"], paragraphs=paragraphs, scope=scope,
                              notes=notes, max_claims=max_claims, stealth=stealth)
    else:
        rep = _blocked_report(url or "", res)
        if stealth:
            rep["limitations"].append("--stealth was requested; it is not implemented in this release and never covers logins, paywalls or CAPTCHAs.")
    ev_log = None
    if evidence and status == fnbf_fetch.OK and rep["claims"]:
        kw = {"http_get": http_get, "providers": providers, "env": env}
        if sleep is not None:
            kw["sleep"] = sleep
        ev_log = fnbf_evidence.run_evidence(rep, **kw)
    folder = new_folder(home, rep['subject'].get('title') or url or 'item')
    if source_text:
        (folder / "source.txt").write_text(source_text, encoding="utf-8")
    if fetch_log:
        (folder / "fetch.json").write_text(json.dumps(fetch_log, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "report.md").write_text(fnbf_render.render_markdown(rep, lang), encoding="utf-8")
    lv = fnbf_render.level(rep)
    types: dict[str, int] = {}
    for c in rep["claims"]:
        types[c["claim_type"]] = types.get(c["claim_type"], 0) + 1
    return {"status": status, "exit": EXIT[status], "folder": folder, "report": rep, "fetch": fetch_log,
            "claims": len(rep["claims"]), "types": types, "level": lv, "level_text": fnbf_render.level_text(lv, lang),
            "hint": HINTS.get(status, ""), "evidence": ev_log, "block": (res.block if res else None), "error": (res.error if res else "")}
