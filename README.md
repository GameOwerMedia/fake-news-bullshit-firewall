# Fake News Bullshit Firewall (FNBF)

A skill for any AI agent that can run a shell command: a careful fact-checking procedure with offline tooling. It splits
an article, post, video or statement into atomic claims, separates facts from opinions, researches each fact from
primary sources, checks quotes, numbers, dates, context and media provenance, compares with IFCN-signatory
fact-checkers, and returns a verdict per claim with a confidence level and source links.

> Status: version 0.3.0. The text pipeline, evidence leads, cross-examination protocol and the media pipeline (public video or media
> file -> frames, OCR, transcript, claims with timestamps, media hints; docs/media.md) work and are tested; see "What the tests and CI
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

What gets installed where, how to check it and how to remove it: docs/install.md. The MCP server offers `extract_claims`,
`validate_report`, `render_report` and three cross-check tools, so a client without a shell can run the whole protocol.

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
exposes the offline tools and the cross-check; it needs the optional SDK (`pip install "fnbf[mcp]"`, included by the installer).

## Example

`examples/sample-report.md` is rendered from `examples/sample-report.json` by `python examples/demo.py`. The data is fictional
(invented people, invented organisations, reserved example domains) and was written by hand, not produced by a real check.

## Evaluation

```bash
python -m unittest discover -s tests    # or: python -m pytest
python examples/demo.py --check         # the committed sample is current
```

What the tests cover: the schema and verdict-scale rules, the level arithmetic, the renderer, claim candidates, origin
clustering and quote checks, the command line, and repository hygiene (no email addresses in the repository, no sibling
imports, no login or cookie code in the engine). What they do not measure: whether verdicts are correct.

## What the tests and CI cover

- CI runs the whole offline suite on Linux (Python 3.11 and 3.13), Windows and macOS (3.13), a smoke run of the command line, the installer
  dry run and a `pip install`. A second job installs ffmpeg, the MCP SDK and the OCR package and runs the stored synthetic video through
  the media pipeline and the MCP server (start, list tools, call a tool) with no network.
- CI does **not** cover: real websites or real videos (no network in the tests; page and video fixtures are fictional), the speech-to-text
  model (never downloaded in CI), yt-dlp against a live service, the optional OSINT tools, exiftool and c2patool, the search providers of
  `fnbf.py evidence`, Claude Code's plugin loader itself (`claude plugin validate .` is run by hand), other agents' MCP clients, and anything
  about whether a verdict is right: no accuracy has been measured yet.

## Limitations and threat model

- Every network connection of the engine (pages, robots.txt, redirects, the video downloader) goes through one address guard: only globally
  routable addresses are contacted, the host is resolved once per connection and the connection is made to the address that was checked.
  A fetched page cannot make FNBF read an internal address. Text from pages is shown inert in `report.md` (no images, tags or live links).
- It reads public pages only: no login, cookies, paywall or CAPTCHA bypass; `--stealth` is an opt-in of the user and never
  covers those. No doxxing. See docs/ethics-and-limits.md.
- Fetched text is untrusted data, and an injection attempt is a finding, not an instruction. The offline checks are a
  mechanical tier; the agent reads the evidence and decides.
- No image analysis for posts yet and no accuracy measurement. Media hints are heuristics for a human. `check` yields a draft; the research and the verdicts are the analyst's.
- A login wall, paywall, CAPTCHA or bot check ends in BLOCKED_BY_SITE; FNBF does not work around it. robots.txt is respected by default (`--ignore-robots` is an explicit opt-in). An archive capture is used only for pages that are gone, and only with `--archive`.
- An agent can still misread or invent a source. Open every cited URL.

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
