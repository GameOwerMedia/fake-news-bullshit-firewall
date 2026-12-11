# Modules: guru, trend, deepfake

FNBF 0.4.0 adds three modules that are one shared code for the whole Bullshit Firewall family (the same input gives the same answer in every tool of the family;
docs/shared-rules.md says which files and how the copies are checked). They are **offline and read-only**: standard library only, no network, no login, no cookie,
no click, no purchase, no form, no POST. What a module reads is what you hand it. Its result is evidence with a confidence, never a verdict.

Every module has one entry point, `run(inputs, ctx=None)`, and returns one format:

```
{"module": "guru", "status": "OK | SKIPPED | BLOCKED_BY_SITE | NO_INPUT | FAILED",
 "signals": [{"id", "kind", "confidence", "modality", "evidence": [...], "note"}],
 "leads": [{"label", "url_or_plan", "manual": true}], "limits": [...], "data": {...}}
```

The `id` of a signal is stable (the same kind with the same evidence always has the same id), so a scorer counts one piece of evidence once. A missing tool is a line in
`limits`, never a failure; a module that raises is turned into `FAILED` with one note (`fnbf_modules.run_module`).

| module | command | MCP tool | does |
|---|---|---|---|
| guru | `fnbf.py guru` | `analyze_guru` | courses and coaches that sell "make money with AI": income claims, the funnel, testimonials, course material, a screenshot of "profits" |
| trend | `fnbf.py trend` | `analyze_trend` | is a topic or post being pushed? (docs/trend.md) |
| deepfake | `fnbf.py deepfake` | `analyze_deepfake` | **skeleton**: shows the provenance already read, says SKIPPED for the detectors |

`fnbf.py doctor` lists the optional tools the modules would use (rapidocr for the text of a screenshot, exiftool and c2patool for metadata and C2PA) and whether they are
installed. Without a tool the module says so and goes on.

## guru

For a source that is a course, a coach or a "how to get rich" seller, in FNBF mostly when the person speaks about health, money, politics or events and the claims need checking.

```
python skills/fake-news-bullshit-firewall/scripts/fnbf.py guru --text-file page.txt                       # the pasted sales page or post
python skills/fake-news-bullshit-firewall/scripts/fnbf.py guru --inputs inputs.json --json                # pages, testimonials, course items, ...
python skills/fake-news-bullshit-firewall/scripts/fnbf.py guru --text-file page.txt --to-report report.json   # claim drafts into a report
python skills/fake-news-bullshit-firewall/scripts/fnbf.py guru --text-file page.txt --blocklist-format domains # the local block list
python skills/fake-news-bullshit-firewall/scripts/fnbf.py guru --screenshot proof.png --ocr-text "..." --claimed-date 2026-11-30
```

Inputs (the file of `--inputs`; all optional, at least one is needed): `text`, `html`, `pages` (the funnel in order, saved as text or HTML), `archive` (public web-archive
captures of the price), `content_items` and `content_sources` (the course side against free public sources you found), `testimonials` (with `base_dir` for the photo files),
`bio`, `products`, `links`, `screenshots`. The command line takes files you name; the MCP tool takes only text and lists, never a path (the screenshot forensics needs a
file: use the command line, or `check_screenshot` with the image as data).

What it returns: signals with a confidence (an income figure with no record behind it, pressure and scarcity, a countdown that restarts, a price ladder, an arithmetic that
does not reconcile in a screenshot, a demo account, testimonials with a reused photo or text, course material copied from free sources, a "sell the dream" business model),
manual leads (regulator warning lists, consumer-protection notices, reverse-image plans; each lead must carry the date you looked), and limits. The module never buys, signs up,
logs in, clicks or submits a form; a funnel step that asks for an email or a card ends the map. **It is not financial advice** and a pattern hit is a lead, not a verdict
about a person.

**How it joins the FNBF pipeline.** The promises the module drafts from the text (`data.claim_drafts`) are added by `--to-report` as ordinary UNCHECKED claims with ids `G1`, `G2`, ...
(the report is created when it does not exist, and `validate` must still pass). From there each one is researched like any claim in SKILL.md; the report says that the drafts came
from the guru module. The guru signals themselves are **not part of the BULLSHIT LEVEL**: the GBF scale parts (income 250, content 150, testimonials 150, urgency 200, business model 150,
terms 100) are not a scale of FNBF and no "guru level" is computed. They are evidence you weigh.

**Block list.** `--blocklist-format txt|domains|ublock` prints the domains seen in the funnel (platforms and shorteners are left out, accounts are never added automatically) for the user's
own screen. The formats are the ones of the Guru Bullshit Firewall byte for byte, headers included (they still say "GBF" on purpose, so the files stay compatible). Nothing is reported or
blocked on any platform.

## trend

See docs/trend.md. In short: `fnbf.py trend --posts posts.json [--report R --claim ID]`, label ORGANIC_LIKELY, MIXED or PUSHED_LIKELY with the sample size, stored in `checks.spread`, 0 points.

## deepfake (skeleton)

`fnbf.py deepfake (--report report.json | --provenance file.json | --file media)` and the MCP tool `analyze_deepfake` return the provenance evidence that was already read (a C2PA manifest,
container tags and the AI signals the media step scored) and the status **SKIPPED** with the reason "not implemented in 0.4.0". The module adds no signals of its own, because the provenance
signals are already scored as `ai_signals` of the claim they bear on, and counting them twice would be wrong. It never decides that a file is or is not a deepfake, and a missing manifest
proves nothing: a manifest can be stripped or faked.

Planned and **not built**: pixel and frame detectors, audio detectors, lip-sync and voice-clone checks (docs/ROADMAP.md). Each will return evidence with a confidence, never a verdict, and will say what it
did not check. `--file` reads the provenance of a local file with exiftool and c2patool when they are installed (a child process, nothing leaves the machine).

## For the maintainer

- The shared files are copied, never edited here. A fix goes to the shared source first and both tools are copied again (docs/shared-rules.md).
- What is FNBF's own: `fnbf_modules.py` (the bounded input of the command line and of MCP, the `checks.spread` projection, the claim drafts, the host tools passed to the modules),
  the commands in `fnbf.py`, the MCP tools in `fnbf_mcp.py`, and the family block in `fnbf_schema.py`.
- The tests: the copied tests of the shared source (`tests/test_guru*.py`, `test_trend.py`, `test_deepfake.py`, pytest style; the unittest suite runs them through
  `tests/test_shared_modules_pytest.py`) and `tests/test_modules.py` (the FNBF wiring). Every one of them is offline.
