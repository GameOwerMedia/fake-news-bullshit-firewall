# Fake News Bullshit Firewall (FNBF)

A skill for any AI agent that can run a shell command: a careful fact-checking procedure with offline tooling. It splits
an article, post, video or statement into atomic claims, separates facts from opinions, researches each fact from
primary sources, checks quotes, numbers, dates, context and media provenance, compares with IFCN-signatory
fact-checkers, and returns a verdict per claim with a confidence level and source links.

> Status: version 0.4.0. The text pipeline, evidence leads, cross-examination protocol, the media pipeline (public video or media
> file -> frames, OCR, transcript, claims with timestamps, media hints; docs/media.md), deep research with an answer gate, an opt-in account-name check and public readers (docs/research.md, docs/handles.md, docs/readers.md) work and are tested; see "What the tests and CI
> cover" below for what that does and does not mean. Evaluation is planned (docs/ROADMAP.md). It is a procedure and a set of helpers for an
> agent, not an oracle: every verdict needs a human reader.

## Promo video

[![FNBF promo video](media/fnbf-showcase-v9-poster.jpg)](media/fnbf-showcase-v9.mp4)

[16:9 (mp4)](media/fnbf-showcase-v9.mp4) · [9:16 (mp4)](media/fnbf-showcase-v9-9x16.mp4)

**Media note.** The people and scenes in the showcase video are AI-generated, and the accounts, posts and events shown in it are
fictional. Any resemblance to real people, accounts or events is unintended.

## Install in one click

Pick your agent and paste one line. The installer is a plain Python script (standard library only, no telemetry): it detects
which agents are on your machine, copies the skill, adds MCP entries, installs the `fnbf` command and prints what it changed.
Add `--dry-run` to see the changes first and `--uninstall` to undo them. Needs Python 3.11+.

| You use | One line |
|---|---|
| **Linux, macOS, WSL** (detects Claude Code, Codex, Gemini CLI, Cursor, Claude Desktop) | `curl -fsSL https://raw.githubusercontent.com/GameOwerMedia/fake-news-bullshit-firewall/main/install.sh \| sh` |
| **Windows** (PowerShell) | `irm https://raw.githubusercontent.com/GameOwerMedia/fake-news-bullshit-firewall/main/install.ps1 \| iex` |
| **Claude Code** (plugin) | `/plugin marketplace add GameOwerMedia/fake-news-bullshit-firewall` then `/plugin install fnbf@fake-news-bullshit-firewall` |
| **Claude Code** (skill + MCP, no plugin) | installer with `--agents claude`, then `claude mcp add --scope user fnbf -- fnbf mcp` |
| **Codex CLI** (AGENTS.md + MCP) | `curl -fsSL <raw-url>/install.sh \| sh -s -- --agents codex` |
| **Gemini CLI** (GEMINI.md + MCP) | `curl -fsSL <raw-url>/install.sh \| sh -s -- --agents gemini` |
| **Cursor** (MCP globally, rules per project) | `curl -fsSL <raw-url>/install.sh \| sh -s -- --agents cursor --project .` |
| **Any MCP client** (Claude Desktop, Windsurf, Zed, ...) | add `{"mcpServers": {"fnbf": {"command": "fnbf", "args": ["mcp"]}}}` to its MCP config |
| **Any agent that reads AGENTS.md** (Jules, Amp, Copilot, Devin, ...) | clone the repository: AGENTS.md is at its root |
| **Just the command line** | `pipx install "fnbf[mcp] @ git+https://github.com/GameOwerMedia/fake-news-bullshit-firewall"` or `uv tool install "fnbf[mcp] @ git+https://github.com/GameOwerMedia/fake-news-bullshit-firewall"` |

`<raw-url>` is `https://raw.githubusercontent.com/GameOwerMedia/fake-news-bullshit-firewall/main`. On Windows pass options with
`$env:FNBF_INSTALL_ARGS = "--agents all"` before the line, or run `.\install.ps1 --agents all` from a clone.

Plugin note: the plugin's MCP server starts with `python3`. On Windows, or wherever the interpreter has another name, set `FNBF_PYTHON`
(for example `py` or the full path of python.exe) before starting Claude Code. The server needs no package: it uses the `mcp` SDK when that is
installed and a built-in stdio server otherwise.

What gets installed where, how to check it and how to remove it: docs/install.md. The MCP server offers 22 tools (the exact list is in docs/install.md):
the offline ones (`extract_claims`, `validate_report`, `render_report`, `find_quote`, `check_screenshot`, `analyze_trend`, `analyze_guru`, `analyze_deepfake`), three cross-check tools, nine research steps, `gate_check` and `read_public`, so a
client without a shell can run the whole protocol. None of them is for the account check.

## Two-model cross-check in any agent

FNBF never calls a model itself, so the cross-check works the same in every agent above: the host agent gives the same packet
to two judges and FNBF merges the answers by fixed rules (docs/cross-exam.md). **Judge B must be a different model family than
judge A** (for example Anthropic and OpenAI, or Google and Meta). The vendor is normalised, so "claude" and "Anthropic" count as one family.

```bash
export FNBF_JUDGE_A="anthropic:claude-opus-4"      # family:model, or just a model name (the family is guessed)
export FNBF_JUDGE_B="openai:gpt-5"                 # or google:gemini-2.5-pro, xai:grok-4, meta:llama, mistral:..., deepseek:...
fnbf crossexam judges                              # shows the setup; exit 0 = two families, exit 3 = degraded
# the same settings in a file: $FNBF_HOME/judges.json  {"A": "anthropic:claude-opus-4", "B": "openai:gpt-5"}
```

With only one family available the check is **never silent about it**: `crossexam judges` and `crossexam prompt` print a notice,
`crossexam merge` refuses two judges of one family, and only with `--allow-single-family` (or `FNBF_ALLOW_SINGLE_FAMILY=1`)
does it merge them, labelled **"single-family check, lower confidence"** in the report, in every claim's cross-exam block and in the markdown,
with confidence one step lower (never HIGH).

## Abstract

Fact checks fail in predictable ways: one verdict for a document that holds many claims, opinions called false,
one tweet repeated by ten outlets counted as consensus, quotes cut loose from their context, old photos with new
captions, detector scores read as proof. FNBF makes the chain of reasoning explicit and machine-checkable: atomic
claims with a type (FACT, OPINION, PREDICTION, SATIRE, QUESTION); a verdict scale that gives opinions no verdict; evidence
with source type, stance and access date; origins counted, not links; a confidence level tied to evidence rules; and
AI-generation signals reported as evidence, never as a verdict. A validator enforces these rules on every report.
No accuracy figure is claimed: the tests show the code does what the method says, not how often the verdicts are right.

## Method

`intake -> claim extraction -> classification -> research plan -> provenance checks -> fact-checker cross-check -> verdict -> report`

The agent follows `skills/fake-news-bullshit-firewall/SKILL.md`. The scripts do the mechanical parts:

| Command | Does |
|---|---|
| `fnbf.py claims` | claim candidates with a type guess, what is checkable, split and injection hints |
| `fnbf.py check` | fetches a public page (or takes pasted text), extracts text and claim candidates, writes a draft `report.json` and `report.md` (docs/check-pipeline.md) |
| `fnbf.py evidence` | Phase 2: leads from search providers (ClaimReview, OpenAlex, Crossref, Wikipedia, Wikidata, Eurostat, ISAP, GDELT) for the claims of a report (docs/evidence.md) |
| `fnbf.py ifcn` | dated IFCN signatories snapshot: info, lookup, refresh |
| `fnbf.py crossexam` | two-judge cross-examination: prompts, JSON contract, rule-based merge (docs/cross-exam.md) |
| `fnbf.py attribution` | opt-in, one public account of a public figure or organisation (maigret) |
| `fnbf.py aibf` | optional: the sibling AIBF as an external read-only CLI (docs/integrations.md) |
| `fnbf.py intake` | opens a check folder with a report skeleton |
| `fnbf.py validate` | enforces the schema and the verdict-scale rules |
| `fnbf.py level` | the BULLSHIT LEVEL (0-999) with its parts |
| `fnbf.py render` | the markdown report, `--lang en` or `--lang pl` |
| `fnbf_verify.py check` | independent origins, support per source, contradiction cues |
| `fnbf_verify.py quote` | exact, normalised, near or partial quote match, with its context window |

More in docs/method.md, docs/verdict-scale.md, docs/report-template.md, docs/source-reliability.md,
docs/manipulation-patterns.md and docs/ethics-and-limits.md.

## Usage

Requirements: Python 3.11 or newer. No third-party packages are needed. Optional tools add evidence:
`yt-dlp`, `ffmpeg`/`ffprobe`, `rapidocr`, `faster-whisper`, `exiftool`, `c2patool` (the media pipeline; each is optional and `doctor` shows what is installed).

```bash
python skills/fake-news-bullshit-firewall/scripts/fnbf.py doctor
python skills/fake-news-bullshit-firewall/scripts/fnbf.py claims --file examples/sample-post.txt
python skills/fake-news-bullshit-firewall/scripts/fnbf.py check --file examples/sample-post.txt --title "Sample" --lang pl
python skills/fake-news-bullshit-firewall/scripts/fnbf.py check https://example.com/some-public-article
python skills/fake-news-bullshit-firewall/scripts/fnbf.py check --file clip.mp4   # Phase 3: video or audio (docs/media.md)
python skills/fake-news-bullshit-firewall/scripts/fnbf.py validate examples/sample-report.json
python skills/fake-news-bullshit-firewall/scripts/fnbf.py level examples/sample-report.json
python skills/fake-news-bullshit-firewall/scripts/fnbf.py render examples/sample-report.json --lang en
python skills/fake-news-bullshit-firewall/scripts/fnbf_verify.py selftest
```

As a skill: run the one-liner in "Install in one click", or copy `skills/fake-news-bullshit-firewall` into your agent's skills folder,
and ask "fact-check this" with a link or pasted text. For agents that read `AGENTS.md`, see AGENTS.md. A stdio MCP server (`fnbf mcp`)
exposes the offline tools, the cross-check and the research steps, the gate and the readers (not the account check); no tool takes a file or folder path or a program name (what each tool takes: docs/research.md, section MCP); it needs the optional SDK (`pip install "fnbf[mcp]"`, included by the installer).

## Quotes, screenshots and the modules (0.4.0)

All offline, all read-only, none logs in, clicks, buys or sends a request; each result is evidence for you to weigh, never a verdict.

```bash
fnbf quote find "<words>" --speaker "<public figure or organisation>"   # research plan for a QUOTE claim (docs/quotes.md)
fnbf screenshot shot.png --claimed-handle someone --ocr-text "..."     # hints for a screenshot, stored in checks.screenshot (docs/media.md)
fnbf trend --posts posts.json --report report.json --claim C1           # is a topic pushed? context, 0 points (docs/trend.md)
fnbf guru --text-file page.txt --to-report report.json                  # a course or coach: evidence, claim drafts, never advice (docs/modules.md)
fnbf deepfake --report report.json                                       # skeleton: provenance only, detectors not built (docs/modules.md)
fnbf family report.json --write                                          # the bf.verdict/1 block of the family, scale 0-999 (docs/verdict-scale.md)
```

`trend`, `guru` and `deepfake` are one shared code with the sibling Bullshit Firewall tools, copied here with a hash table that a test checks (docs/shared-rules.md). A pushed claim can be true, so the spread adds 0 points;
the guru signals are not part of the BULLSHIT LEVEL and the promises they find go through the normal verification as unchecked claims; the deepfake detectors for pixels and audio are planned, not built.

## Deep research, answer gate, account check, readers

Four commands added in 0.4.0, all standard library only and all fetching through the one address guard. Each has its own page; this is the
short version with one example each. None of them promises an answer without hallucinations: the gate **reduces** unsupported
sentences and says how many it removed or marked.

### `research` and `gate` (docs/research.md)

`research` plans sub-questions from the claims of a `check` report, stores the pages you (or `research fetch`) read, and stores the exact
passages as evidence, checked verbatim at once. Search is whatever search tool your agent already has: it passes the result list to
`research results`; FNBF scrapes no search result page. With `FNBF_SEARXNG_URL` set it can ask your own SearXNG instance instead (a public address, or `localhost` with `FNBF_SEARXNG_ALLOW_LOCALHOST=1`; an instance on a private home-network address is refused, see SECURITY.md).
`gate check` then checks every factual sentence of the finished rationale against the passage it cites (citation present and real,
passage in the stored page, numbers, dates, names and negation in the passage, at least two independent origins) and marks the sentences
it cannot support `UNSUPPORTED`. `--strict` removes the UNSUPPORTED sentences and **only** those: a sentence that rests on one origin stays, with its
`[single source]` mark. Without `--strict-untagged`, a sentence with no citation, number, date, name or tag is **not checked** (it keeps the label
NON-FACTUAL and the header counts it as "Not checked (no citation or tag)"); with the switch every such sentence needs a citation or a tag, which is
what the skill's own workflow uses. `render` shows the header with the counts per label. Without judges the header says "entailment not checked" (with judges for only some sentences it says "partially checked" and gives the counts), and without
them the gate cannot see meaning: an independent verifier kept 8 of 12 sentences that changed the meaning of their passage without changing a
number, name or date ("released before" for "released on", an invented verb, swapped roles) in strict mode, marked single source
(reported to the author, not reproduced in this repository).

```bash
F="python skills/fake-news-bullshit-firewall/scripts/fnbf.py"; D=examples/research-demo; RUN=runs/demo
$F research from-report $D/report.json --run $RUN
$F research results --run $RUN --query "harbor bridge opening date" --subq Q1 --results $D/results.json
$F research add-text --run $RUN --url https://example.org/harbor-bridge --text-file $D/harbor-bridge.txt --title "Harbor Bridge opens to traffic" --published 2026-12-02
$F research evidence --run $RUN --items $D/evidence.json
$F research attach $D/report.json --run $RUN --out-report $RUN/report.json
$F gate check --run $RUN --report-json $RUN/report.json --out-report $RUN/report.gated.json
$F render $RUN/report.gated.json --lang en        # "[UNSUPPORTED G5: number '900 million dollars' is not in the span]"
```

Measured on the stored fixtures with `python tests/catch_rate.py` (29 fictional pages). The fixtures, the gate and the mutants share an
author, so this is an **upper bound**, not a promise:

| Set | Rows | Removed or marked | Passed |
|---|---|---|---|
| Hand-written wrong, unsupported and known-limit sentences | 55 | 49 (89%) | 4 (known limits), 2 flagged single-source |
| of which the first 39 rows | 39 | 34 (87%) | 4 (known limits), 1 flagged single-source |
| of which 16 rows added later for cases found in testing | 16 | 15 | 0, 1 flagged single-source (a slash date is read month first in English) |
| Generated mutants of supported sentences (number, date, entity, negation, unit) | 44 | 43 (98%) | 0, 1 flagged single-source |
| Good sentences kept as supported | 24 | 24 kept, 0 false alarms | |
| Sentences that rest on one origin | 7 | flagged single-source: 7 | 0 |

The first 39 rows did not contain the cases found later in testing (a claim in a heading or after an unclosed code fence, a two-word sentence
with a number, `Mark` matched to `market`, `5‰` read as `5%`, `1.234` read as 1234, and others), so their 87% hid them: run against the earlier
code, none of the 16 added rows was removed or marked.

What it cannot catch: a wrong source that looks primary, cherry-picking, a true passage used for a wrong conclusion that keeps every number,
name and date (a swapped verb, an invented cause, swapped roles: four such rows pass), words beyond twenty, relative dates, languages other than
English and Polish, and injection wording it has no pattern for. Only judges (G8, G9) can see the paraphrase errors, and judges disagree with people.
It also gives false alarms: a correct sentence is marked `UNSUPPORTED` when the cited span does not contain the name the sentence uses (the sentence says "The Eiffel Tower is 330 metres tall", the span says "The tower is 330 metres tall"; G5 reports that the name `Eiffel` is not in the span). Quote a span that carries the full name, or word the sentence like the span.

How it reads some inputs (details in docs/research.md): a slash date such as `05/06/2024` is read **month first in English** (6 May; day first in Polish and
with dots) and in one reading only; an `[opinion]` or `[summary]` tag is ignored when the sentence has a number or a date (a name alone does not
override it); headings, code lines and very short sentences are checked when they carry a number, a date, a name or a citation; a zero-width or
other format character inside a name is removed before matching.

### `handle`: the opt-in account-name check (docs/handles.md)

Does an account with this exact name exist on this named site? Evidence for one claim in a post, never a people search and never an identity
claim. One name per call, an explicit `--acknowledge-opt-in`, a stated purpose, at most 8 named sites, never scheduled, never in batch, refused in
CI, stops at the first block. 17 sites can be checked and 14 are listed as "cannot be checked without login" (they return `UNKNOWN` with the reason
and make no request); rule dates are in docs/handles.md. Not exposed over MCP.

```bash
python skills/fake-news-bullshit-firewall/scripts/fnbf.py handle sites --format text          # offline
python skills/fake-news-bullshit-firewall/scripts/fnbf.py handle check --name example-maintainer --site github --purpose "verify the account named in post 123" --acknowledge-opt-in
```

### `read`: public readers (docs/readers.md)

One envelope for a public page, a feed, GitHub, Wikipedia, Wikidata, Mastodon, Bluesky, Hacker News, a DOI, YouTube metadata and captions (with yt-dlp
you install). The text comes back inside `<<<UNTRUSTED-CONTENT hash ...>>>` blocks. Unverified live: the Internet Archive reader and the opt-in
third-party proxy (r.jina.ai, which would receive the URL; off unless you pass `--allow-third-party jina`).

```bash
python skills/fake-news-bullshit-firewall/scripts/fnbf.py read sources      # offline: readers, state, dates
python skills/fake-news-bullshit-firewall/scripts/fnbf.py read github repo GameOwerMedia/fake-news-bullshit-firewall
```

### What leaves the machine

| Command | What is sent, and to whom |
|---|---|
| `check`, `evidence` | The page you name (one GET, robots.txt first), and short queries to the search and data APIs listed in docs/evidence.md. |
| `check` on media | The video download for public videos (yt-dlp). Frames, OCR and speech recognition run locally; rapidocr may download its own models the first time it runs. |
| `research fetch` | One GET per URL to that page's host, after `/robots.txt` of that host (as `check` does; `--ignore-robots` opts out). Other `research` steps and `gate` send nothing. |
| `research search` | Your query, to the SearXNG instance you named: through the address guard (a public address; an instance on a private home-network address is refused), or, only with `FNBF_SEARXNG_ALLOW_LOCALHOST=1`, to `localhost` or a loopback address. SECURITY.md has the details. |
| `handle check` | One GET per named site, with the name you typed. |
| `read` | One to six GETs to the source named in docs/readers.md; the URL to r.jina.ai only with `--allow-third-party jina`. |
| `quote find`, `screenshot`, `trend`, `guru`, `deepfake`, `family` | Nothing. They read the text, the file or the posts you give them; the optional OCR and exiftool and c2patool run as local child processes on this machine. |
| MCP server | Nothing by itself; its tools do what the commands above do. |

## Example

`examples/sample-report.md` is rendered from `examples/sample-report.json` by `python examples/demo.py`. The data is fictional
(invented people, invented organisations, reserved example domains) and was written by hand, not produced by a real check.

## Evaluation

```bash
python -m unittest discover -s tests    # the whole suite, one process (needs pytest for the reader tests: pip install pytest)
python -m pytest -q tests/reach         # the reader and account-check tests on their own
python tests/catch_rate.py              # the catch-rate table of the answer gate
python examples/demo.py --check         # the committed sample is current
```

What the tests cover: the schema and verdict-scale rules, the level arithmetic, the renderer, claim candidates, origin
clustering and quote checks, the command line, and repository hygiene (no email addresses in the repository, no sibling
imports, no login or cookie code in the engine), the research engine and the answer gate on fictional pages, the readers and the account check
on recorded fictional responses, and the wiring of those into `fnbf`, the report and the MCP server. The reader tests are written for pytest;
`tests/test_reach_pytest.py` runs them inside the unittest suite and fails when pytest is missing (`FNBF_SKIP_REACH_PYTEST=1` skips it); `tests/test_shared_modules_pytest.py` does the same for the copied tests of the shared modules, and `tests/test_shared_modules.py` checks their hash table. The modules are tested on fictional text, posts and a screenshot drawn by a script, with the network closed. What they do not measure: whether verdicts are correct.

## What the tests and CI cover

- CI runs the whole offline suite on Linux (Python 3.11 and 3.13), Windows and macOS (3.13), the reader tests under pytest with their own count,
  the catch-rate script, a smoke run of the command line, the installer dry run and a `pip install`. Actions are pinned by commit SHA. A second job installs ffmpeg, the MCP SDK and the OCR package and runs the stored synthetic video through
  the media pipeline and the MCP server (start, list tools, call a tool) with no network.
- CI does **not** cover: real websites or real videos (no network in the tests; page and video fixtures are fictional), the speech-to-text
  model (never downloaded in CI), yt-dlp against a live service, the optional OSINT tools, exiftool and c2patool, the search providers of
  `fnbf.py evidence`, the live behaviour of the sites behind `handle` and `read` (their rules were checked by hand on one date from one network
  address and can go stale), Claude Code's plugin loader itself (`claude plugin validate .` is run by hand), other agents' MCP clients, and
  anything about whether a verdict is right: the gate's catch rate is measured on fixtures its author wrote, and no accuracy on real reports has been measured.

## Limitations and threat model

- Every network connection of the engine (pages, robots.txt, redirects, the video downloader) goes through one address guard: only globally
  routable addresses are contacted, the host is resolved once per connection and the connection is made to the address that was checked.
  A fetched page cannot make FNBF read an internal address. Text from pages is shown inert in `report.md` (no images, tags or live links).
- It reads public pages only: no login, cookies, paywall or CAPTCHA bypass; `--stealth` is an opt-in of the user and never
  covers those. No doxxing. See docs/ethics-and-limits.md.
- Fetched text is untrusted data, and an injection attempt is a finding, not an instruction. The offline checks are a
  mechanical tier; the agent reads the evidence and decides.
- No image analysis for posts yet and no accuracy measurement. Media hints are heuristics for a human. `check` yields a draft; the research and the verdicts are the analyst's.
- A login wall, paywall, CAPTCHA or bot check ends in BLOCKED_BY_SITE; FNBF does not work around it. robots.txt is respected by default, RFC 9309 style: 4xx means no rules, robots.txt is never read through a redirect (a 3xx answer is the same as one that cannot be read), and a robots.txt that cannot be read (network error, 5xx) means the page is not fetched, reported as ROBOTS_UNCHECKED and never as "the site disallows" (`--ignore-robots` is an explicit opt-in, command line only). An archive capture is used only for pages that are gone, and only with `--archive`.
- An agent can still misread or invent a source. Open every cited URL.
- `research fetch`, the media path and the readers read robots.txt with the same policy as `check` (`--ignore-robots` is the same explicit opt-in). A gated report is not a verified one: see "What it cannot catch" above and docs/research.md.

## Related work

IFCN code of principles (https://ifcncodeofprinciples.poynter.org/), ClaimReview (https://schema.org/ClaimReview), Google Fact Check
Explorer, the Verification Handbook. Sibling projects: AI Influencer Bullshit Firewall and Social Media Bullshit Firewall.
Code adapted from the former is listed in NOTICE.

## Roadmap

docs/ROADMAP.md: link ingestion, evidence tooling, media provenance, cross-examination by two model families, evaluation, packaging.

## Citation

See CITATION.cff.

## License

Apache License 2.0 (see LICENSE and NOTICE). The names "FNBF", "Fake News Bullshit Firewall" and "Bullshit Firewall" and the
logo are trademarks of OverJK; see TRADEMARKS.md. Contact is via GitHub only: [issues](https://github.com/GameOwerMedia/fake-news-bullshit-firewall/issues).
