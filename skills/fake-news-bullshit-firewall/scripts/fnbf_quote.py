"""fnbf_quote - a research plan for a QUOTE claim: where to look for the FIRST record of the words, in what order, with which queries.

  fnbf.py quote find "<words>" --speaker "<public figure or organisation>" [--claimed-source URL] [--claimed-date YYYY[-MM[-DD]]] [--json]

Offline and read-only: the plan is text. Nothing is searched, fetched or opened by this module; the queries are for the agent's own search
tool and the links are for a human to open (docs/quotes.md). The plan covers the claimed words (normalised, with a fingerprint), queries
with the exact phrase and with a negation, the order of the search (the speaker's own channel and the full recording or transcript, then
archive.org and book search, then parliamentary and court records, then fact-checkers) and the comparison step, which is
`fnbf_verify.py quote` (word for word against a source text). A suggested attribution status is a suggestion: the analyst decides.

The words of a private person are context only (SKILL.md, the verdict scale): a speaker that reads as a private person is refused.
The database of known misattributed quotes is planned (docs/ROADMAP.md) and is not part of this module.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
import urllib.parse

import fnbf_claims
import fnbf_schema
import fnbf_verify

PLAN_SCHEMA = "fnbf.quote-plan/1"
MAX_WORDS_CHARS = 1000
MAX_SPEAKER_CHARS = 120
FRAGMENT_WORDS = 10          # a long quotation is also searched by its first and its last ten words (engines cut long phrases)
_DATE_RE = re.compile(r"^\d{4}(?:-\d{2}(?:-\d{2})?)?$")
_INVISIBLE = {ord(c): None for c in "\u200b\u200c\u200d\u200e\u200f\u061c\u2060\ufeff\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"}
_QUOTE_CHARS = "\"'\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u201f\u00ab\u00bb"


class QuoteError(ValueError):
    """A problem with the input: one clear line for the user."""


def clean(text, limit: int) -> str:
    """One line of plain text: control, bidirectional and invisible characters dropped, whitespace folded, length bounded."""
    s = unicodedata.normalize("NFKC", "" if text is None else str(text)).translate(_INVISIBLE)
    s = "".join(" " if ch in "\r\n\t\x0b\x0c\x85\u2028\u2029" else ch for ch in s)
    s = "".join(ch for ch in s if ch >= " " and ch != "\x7f")
    return re.sub(r" +", " ", s).strip()[:limit]


def normalize(words: str) -> dict:
    """The words as the comparison sees them: quote styles and dashes unified; `loose` also drops case, accents and punctuation.
    The fingerprint is a hash of the loose form, so the same words written differently give the same fingerprint."""
    plain = fnbf_verify.norm_text(words).strip(_QUOTE_CHARS + " ")
    loose = fnbf_verify.norm_text(plain, loose=True)
    return {"text": plain, "loose": loose, "word_count": len(loose.split()),
            "fingerprint": "sha256:" + hashlib.sha256(loose.encode("utf-8")).hexdigest()[:16]}


def _phrase(text: str) -> str:
    return '"' + text.replace('"', "").strip() + '"'


def _fragments(plain: str) -> list:
    """The first and the last FRAGMENT_WORDS words of a long quotation, taken from the plain text so that the query keeps its spelling."""
    toks = plain.split()
    if len(toks) <= 2 * FRAGMENT_WORDS:
        return []
    return [" ".join(toks[:FRAGMENT_WORDS]), " ".join(toks[-FRAGMENT_WORDS:])]


def check_date(value) -> str:
    if value in (None, ""):
        return ""
    s = clean(value, 20)
    if not _DATE_RE.match(s) or (len(s) == 10 and not fnbf_schema._is_date(s)) or (len(s) == 7 and not 1 <= int(s[5:7]) <= 12):
        raise QuoteError("--claimed-date must be YYYY, YYYY-MM or YYYY-MM-DD")
    return s


def check_source(value) -> str:
    if value in (None, ""):
        return ""
    s = clean(value, 2000)
    if not fnbf_schema._is_http(s):
        raise QuoteError("--claimed-source must be an http(s) address without credentials")
    return s


def _link(label: str, url: str) -> dict:
    return {"label": label, "url": url, "opened_by": "a human"}


def _step(order: int, stage: str, what: str, queries: list, links: list, note: str = "") -> dict:
    return {"order": order, "stage": stage, "what": what, "queries": queries, "links": links, "note": note, "manual": True}


def plan(words: str, speaker: str, claimed_source: str | None = None, claimed_date: str | None = None) -> dict:
    """The research plan for one QUOTE claim. Raises QuoteError for input that cannot be planned."""
    w = clean(words, MAX_WORDS_CHARS + 1)
    if not w:
        raise QuoteError("give the quoted words")
    if len(w) > MAX_WORDS_CHARS:
        raise QuoteError(f"the quoted words are longer than {MAX_WORDS_CHARS} characters; give the sentence that is claimed, not the article")
    who = clean(speaker, MAX_SPEAKER_CHARS)
    if not who:
        raise QuoteError("--speaker is required: the public figure or organisation the words are credited to")
    kind = fnbf_claims.speaker_kind(who, who)          # the name is read twice: as the speaker and as the sentence that carries the private cues
    if kind == "private" and not any(c in who.lower() for c in fnbf_claims.PRIVATE_CUES):
        kind = "unknown"                                # a bare one-word name is not enough to refuse: a public figure is often named by surname
    if kind == "private":
        raise QuoteError("the speaker reads as a private person (a witness, relative, resident): their words are context only and are not searched; "
                         "use a public figure or an organisation")
    source, date = check_source(claimed_source), check_date(claimed_date)
    norm = normalize(w)
    if not norm["loose"]:
        raise QuoteError("the quoted words hold no letters or digits")
    phrase, who_q = _phrase(norm["text"]), _phrase(who)
    frags = _fragments(norm["text"])
    exact = [phrase] + [_phrase(f) for f in frags]
    with_speaker = [f"{q} {who_q}" for q in exact]
    before = f" before:{date}" if date else ""

    def enc(q):
        return urllib.parse.quote(q, safe="")
    base_q = exact[0]
    steps = [
        _step(1, "own-channel-and-full-recording",
              "Look first for the speaker's own record: their official site, press office and verified channels, and the full recording or transcript of "
              "the event the words are said to come from. A clip, a post or an article is not that record.",
              with_speaker + [f"{who_q} full transcript OR \"full video\" OR \"full speech\" OR \"full interview\"" + before],
              [], "Search the speaker's own site too (the address you know to be theirs). Read the sentences before and after the words: "
                  "`fnbf_verify.py quote` prints a context window."),
        _step(2, "archives-and-books",
              "Search the archives and books for the oldest copy of the phrase: the Internet Archive (full text), book search, and the captures of the page "
              "that carries the quote now.",
              exact + ([f"{phrase}{before}"] if date else []),
              [_link("archive.org full-text search", "https://archive.org/search?query=" + enc(base_q) + "&sin=TXT"),
               _link("book search", "https://www.google.com/search?tbm=bks&q=" + enc(base_q))]
              + ([_link("Wayback Machine captures of the claimed source", "https://web.archive.org/web/*/" + source)] if source else []),
              "The oldest copy is the best lead to the original. A copy older than the claimed date shows the date is wrong; one that gives another speaker shows the attribution is wrong."),
        _step(3, "parliamentary-and-court-records",
              "Search parliamentary records, court transcripts, official gazettes and government press archives: they are PRIMARY sources and date their entries.",
              [f"{phrase} parliament OR hansard OR \"official record\" OR \"court transcript\" OR \"press release\"", f"{who_q} {phrase} transcript"],
              [], "Use the speaker's own country and institution; the plan does not guess which one."),
        _step(4, "fact-checkers",
              "Only then the fact-checkers (signatories of the IFCN): a rating is a lead to their sources, not evidence by itself.",
              [f"{phrase} fact check", f"{who_q} {phrase} fact check"],
              [_link("Google Fact Check Explorer", "https://toolbox.google.com/factcheck/explorer/search/" + enc(norm["text"]))],
              "`fnbf.py evidence REPORT` adds ClaimReview leads from the configured providers; `fnbf.py ifcn lookup DOMAIN` tells whether an outlet is a signatory."),
    ]
    short = frags[0] if frags else norm["text"]
    negation = [
        {"query": f"{who_q} {_phrase('never said')} {_phrase(short)}", "why": "a denial by the speaker or their office"},
        {"query": f"{phrase} {_phrase('did not say')} OR misattributed OR \"fake quote\" OR \"no evidence\"", "why": "fact-checks and corrections of the words"},
        {"query": f"{phrase} misquoted OR \"out of context\" OR \"full quote\"", "why": "the full sentence, when the words are a cut"},
    ]
    return {
        "schema": PLAN_SCHEMA,
        "words": norm,
        "speaker": {"name": who, "kind_guess": kind,
                    "note": "an unknown kind means the name alone does not say whether this is a public figure; if it is a private person, the words stay context only" if kind == "unknown" else ""},
        "claimed_source": source, "claimed_date": date,
        "steps": steps,
        "negation_queries": negation,
        "compare": {"tool": "fnbf_verify.py", "argv": ["quote", "--quote", norm["text"], "--source-file", "FILE"],
                    "what": "Word-for-word against the text of each source you found (saved as a file): EXACT, NORMALIZED, NEAR, PARTIAL or NOT_FOUND, with the context window. "
                            "Run it on the first record, then on the source of the claim."},
        "status_guide": {
            "attribution_status_suggestion": {
                "CONFIRMED": "EXACT or NORMALIZED in the first record, said by this speaker, in the same sense",
                "OUT_OF_CONTEXT": "the words are there, the sentences around them reverse or change the meaning",
                "ALTERED": "NEAR or PARTIAL: the first record has different wording",
                "WRONG_SPEAKER": "the first record gives another speaker",
                "NOT_FOUND": "nothing in the own channel, the full record, the archives and the official records (all searched), not in one place only",
                "UNCLEAR": "the first record could not be reached or read",
            },
            "note": "A suggestion only: the analyst decides the status and the verdict. Absence from one source proves nothing; "
                    "FABRICATED_QUOTE needs the whole search above and is the analyst's call.",
        },
        "limits": ["Nothing was searched: the queries are for your own search tool and the links are for a human to open.",
                   "The database of known misattributed quotes is planned and is not used.",
                   "A quote is judged on attribution and context, not on whether what was said is true."],
    }


def render_text(p: dict) -> str:
    """The plan as plain text. Every value that came from the user is already cleaned; nothing here is markup or a shell line."""
    w, sp = p["words"], p["speaker"]
    out = ["QUOTE plan (offline: nothing was searched)",
           f"words: {w['text']}",
           f"normalised: {w['loose']}  ({w['word_count']} words, {w['fingerprint']})",
           f"speaker: {sp['name']} (kind guess: {sp['kind_guess']})" + (f"\n  {sp['note']}" if sp["note"] else "")]
    if p["claimed_source"]:
        out.append(f"claimed source: {p['claimed_source']}")
    if p["claimed_date"]:
        out.append(f"claimed date: {p['claimed_date']}")
    out.append("")
    for s in p["steps"]:
        out.append(f"{s['order']}. {s['stage']}: {s['what']}")
        out += [f"   query: {q}" for q in s["queries"]]
        out += [f"   link ({k['opened_by']} opens it): {k['label']}: {k['url']}" for k in s["links"]]
        if s["note"]:
            out.append(f"   note: {s['note']}")
    out += ["", "negation queries (denials, corrections, the full quote):"]
    out += [f"   {n['query']}   ({n['why']})" for n in p["negation_queries"]]
    out += ["", "compare: " + p["compare"]["what"],
            "   fnbf_verify.py quote --quote <the words above> --source-file FILE",
            "", "suggested attribution status (a suggestion; the analyst decides):"]
    out += [f"   {k}: {v}" for k, v in p["status_guide"]["attribution_status_suggestion"].items()]
    out += ["", p["status_guide"]["note"], ""] + [f"limit: {x}" for x in p["limits"]]
    return "\n".join(out)
