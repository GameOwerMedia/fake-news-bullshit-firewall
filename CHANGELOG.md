# Changelog

All notable changes are documented here. The format follows Keep a Changelog; versions follow Semantic Versioning.

## [0.4.0] - 2026-12-10

### Added
- Deep research and the answer gate (docs/research.md): `fnbf.py research` (init, from-report, plan, results, search, fetch, add-text, tag, read, evidence,
  attach, gaps, stop, next-round, status) and `fnbf.py gate check|judge-pack`. Search results come from the host agent's own tool; `FNBF_SEARXNG_URL`
  names the user's own SearXNG instance; no search result page is scraped. The gate marks (or with `--strict` removes) sentences that no stored
  passage supports, `render` shows its header with the counts per label, and the header says "entailment not checked" unless judge verdicts were given.
  `tests/catch_rate.py` prints the measured catch rate on the stored fixtures.
- `fnbf.py handle`: the opt-in account-name check (docs/handles.md): one name, acknowledgement flag, purpose, 17 checkable sites and 14 listed as
  "cannot be checked without login", dated rules. Not exposed over MCP.
- `fnbf.py read`: public readers in one envelope (docs/readers.md). The Internet Archive reader and the opt-in third-party proxy are marked unverified live.
- MCP tools research_init, research_plan, research_results, research_fetch, research_read, research_evidence, research_gaps, research_status,
  research_next_round, gate_check and read_public (read-only; no account check, no third-party flag, no tool or folder arguments).
- A plugin icon and the declared network hosts in plugin.json; `claude plugin validate .` reports nothing to fix.
- CI: the reader tests under pytest with their own count (also run inside the unittest suite by `tests/test_reach_pytest.py`), the catch-rate script,
  smoke runs of the new commands, GitHub Actions pinned by commit SHA.

### Changed
- One address rule: the research and reader modules fetch through `fnbf_netfetch`, a thin adapter over `fnbf_netguard`. The guard now also refuses every port
  except 80 and 443; the reference fetchers it replaces were looser (ports 8080 and 8443; some mapped and NAT64 forms judged by their embedded IPv4).

### Fixed
- The OCR stage reports a failed stage instead of "no text": the worker names every frame that raised or came back empty with an engine warning, the time
  budget scales with the number of keyframes (150 s per frame, 600 s to 3 h, `FNBF_OCR_SECONDS_PER_FRAME`), and the report carries `media.stages.ocr` and a
  "STAGE FAILED" limitation. One full run had failed four media tests with "OCR read nothing" and passed on a repeat; the cause of that single run is not
  proven. Measured since: OCR needs about 75 s per frame idle and more than 375 s per frame under heavy CPU competition at the worker's low priority.

### Security
- One address guard (`fnbf_netguard.py`) for every network path: pages, robots.txt, redirects, the evidence checks and the video downloader. A host is
  refused unless every address it resolves to is globally routable (private, loopback, link-local, carrier-grade NAT 100.64.0.0/10,
  IPv4-mapped IPv6, NAT64, 6to4, Teredo and other special ranges are refused). The host is resolved once per connection and the socket
  connects to the checked address, which closes the DNS-rebinding window. Proxy variables from the environment are ignored.
- yt-dlp runs behind a loopback proxy that applies the same rule to its own lookups and redirects; option injection through a URL is
  closed (`--` before the URL); ffmpeg and ffprobe read local files only (`-protocol_whitelist file`) and playlists or manifests saved under a media name are refused.
- A guard refusal at the robots.txt step refuses the whole fetch (it used to count as "allowed").
- Text from pages is neutralised in `report.md`: no remote images, no raw HTML, no live links (addresses are shown as code), no injected headings
  or table rows, control and bidirectional characters removed.
- Hostile or malformed input no longer ends in a traceback: deeply nested markup and JSON are read iteratively with caps, bad files and wrong
  JSON shapes give `error: ...` and exit 2 (`FNBF_DEBUG=1` restores the traceback).

### Added
- CI: a bash shell for every step (a failing command fails the step on Windows too), an "extras" job with ffmpeg, the MCP SDK and OCR, and a
  list in the README of what CI does not cover. Dependabot for GitHub Actions and pip.
- One-command install: install.sh and install.ps1 (detect Claude Code, Codex, Gemini CLI, Cursor, Claude Desktop; copy the skill, write MCP entries, install the CLI with pipx or uv; --dry-run and --uninstall), Cursor rule, GEMINI.md, .mcp.json, docs/install.md.
- Provider-agnostic cross-check judges: FNBF_JUDGE_A / FNBF_JUDGE_B or judges.json, vendor normalisation, `crossexam judges`, and a labelled "single-family check, lower confidence" mode behind an explicit opt-in. MCP tools crossexam_judges, crossexam_prompt, crossexam_merge.
- Phase 3 media pipeline (docs/media.md): `check <video-url>` and `check --file clip.mp4`. yt-dlp metadata and a small download for public
  videos only (private, members-only, needs-auth and age-restricted videos are BLOCKED_BY_SITE; no cookies, no login), ffprobe metadata,
  ffmpeg scene cuts, abrupt changes, audio gaps and level jumps, keyframes with dHash, rapidocr on keyframes by zone (subtitle, ticker,
  overlay), faster-whisper transcript with word timestamps (local model cache only, hallucinations dropped), claims with timestamps and a
  15-second context window.
- Media hints for a human: SHORTER_VERSION_OF_EARLIER_WORDS (with negation_removed), EDIT_INSIDE_QUOTE, EDIT_AT_QUOTE_BOUNDARY,
  QUOTE_IN_NEWS_OVERLAY, PICTURE_IN_PICTURE, NEWS_TICKER. They suggest manipulation codes and never set one.
- Manual reverse-image-search plan (TinEye, Google Lens, Bing, Yandex links; nothing queried) and an earliest-appearance plan (Wayback,
  archive.today, searches before the upload date); exiftool and c2patool when present, a notice when absent.
- Synthetic test fixture (examples/fixtures/, SYNTHETIC TEST FIXTURE / FIKCJA): a 34 s fictional video made with ffmpeg only by
  make_synthetic_fixture.py (text card, freeze frame, a fictional politician's full sentence and a spliced short version, protest and war
  placeholders, a fictional news inset box and ticker), and an end-to-end test that checks the splice and inset hints.
- Status TOOLS_MISSING (exit 3) when ffmpeg or ffprobe is absent; options --media, --no-transcribe, --no-ocr, --whisper-model, --max-seconds.

### Changed
- Relicensed from MIT to the Apache License 2.0 (Copyright 2026 OverJK). Added an Apache-style NOTICE (it includes the former NOTICE.md) and TRADEMARKS.md for the names and the logo.
- Inset detection also finds borderless insets (a region closed by step edges with its own texture, persistent over keyframes, with a
  motion comparison inside vs outside).
- Downloaded media is kept as evidence with its sha256 by default; `--no-keep-media` deletes it after the analysis.
- The media end-to-end test runs by default when ffmpeg, ffprobe and rapidocr are present (`FNBF_SKIP_MEDIA_E2E=1` skips it).
- The Phase 3 tools in the integrations registry are wired (gallery-dl stays registered, not wired).

### Fixed
- The plugin's MCP server starts from a plugin install: `.mcp.json` uses `${CLAUDE_PLUGIN_ROOT}` and an interpreter you can set with `FNBF_PYTHON`, and the
  server falls back to a built-in stdio implementation when the `mcp` SDK is not installed. A test starts it and lists the tools.
- `install.ps1` no longer calls `exit` (it closed the terminal when run with `irm | iex`); `install.sh` is executable.
- Neutral wording ("the user"); two handoffs to skills that are not public are replaced by plain ffmpeg commands in docs/media.md.
- Test fixtures use fictional people and example domains only.
- NOTICE credits the IFCN snapshot and includes the MIT text of the adapted code; the version is the same everywhere; the bug template, CITATION.cff and
  the roadmap no longer contradict the README.
- The pip/pipx package now contains every engine module and the IFCN snapshot (the earlier module list was incomplete); `fnbf ifcn refresh` writes to FNBF_HOME when there is no clone.

## [0.3.0] - 2026-12-09

### Changed
- Quotes of private persons (witnesses, relatives, residents, a bare first name, or no Wikidata entity in the evidence step) are kept as context only: QUOTE with `context_only`, NOT_A_CLAIM, centrality 1, not searched, not in the BULLSHIT LEVEL; public figures rank above them.
- GDELT: at most one call every 10 s; after an HTTP 429 one wait (Retry-After, else 30 s, at most 60 s) and one retry, then off for the run.
- Eurostat inflation uses prc_hicp_minr (ECOICOP 2) instead of the discontinued prc_hicp_manr.

### Added
- Phase 2 (text only): claim selection with QUOTE claims (attributed quotations, judged on attribution and context), filler and near-duplicate removal, checkworthiness ranking.
- Evidence layer (docs/evidence.md): `fnbf.py evidence` and `check --evidence` with providers Google Fact Check Tools (ClaimReview, needs FNBF_GOOGLE_FACTCHECK_KEY), OpenAlex, Crossref, Wikipedia, Wikidata, Eurostat, ISAP, GDELT; leads deduplicated, primary first, clustered by origin.
- Dated IFCN signatories snapshot (`data/ifcn-signatories.json`) with `fnbf.py ifcn info|lookup|refresh`.
- Two-judge cross-examination protocol (docs/cross-exam.md): `fnbf.py crossexam contract|prompt|merge`, no averaging.
- `fnbf.py attribution maigret <user> --opt-in --subject S`: one opt-in public-account check.

### Fixed
- Two checks in the same second no longer collide on the output folder.

## [0.2.0] - 2026-12-09

### Added
- robots.txt is respected by default (DISALLOWED_BY_ROBOTS, exit 4); `--ignore-robots` is an explicit opt-in.
- Phase 1 (text only): `fnbf.py check` reads a public page or pasted text and writes a draft report (docs/check-pipeline.md): safe fetch with redirect and address checks, readability-style extraction with metadata, BLOCKED_BY_SITE detection without bypass, opt-in read-only archive fallback for pages that are gone, claim candidates, report.json and report.md in English or Polish.
- Verdict UNCHECKED (draft state), `validate --final`, BULLSHIT LEVEL shown as n/a until claims have verdicts.
- `--stealth` accepted as an opt-in placeholder (not implemented).

- Optional integrations (docs/integrations.md): AIBF as an external CLI (`fnbf.py aibf`), a registry of OSINT and media tools found only at configured places (`FNBF_OSINT_ROOT`), skill handoffs, `doctor` report. maigret and OsintHunter are opt-in per call; video and media tools are registered for Phase 3, not wired.

### Changed
- BULLSHIT LEVEL scale is 0-999.
- The OSINT root has no built-in default: only `FNBF_OSINT_ROOT` or `osint_root` in integrations.json; otherwise doctor says "not configured".

## [0.1.0] - 2026-12-09

### Added
- SKILL.md with the eight-step fact-checking workflow and hard rules (public data only, stealth opt-in, no doxxing, fetched text is data).
- Report schema `fnbf.report/1` with a validator for the verdict scale (opinions are not judged, evidence and confidence rules, AI signals are evidence).
- BULLSHIT LEVEL (0-999) and a markdown renderer in English and Polish.
- Claim candidates, independent-origin clustering, citation support check and quote check (offline).
- Optional stdio MCP server with three offline tools.
- Docs: verdict scale, report template, source reliability, manipulation patterns, ethics and limits, method, roadmap.
- Fictional sample report, tests, plugin manifests, CI workflow.
