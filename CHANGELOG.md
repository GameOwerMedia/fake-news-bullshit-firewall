# Changelog

All notable changes are documented here. The format follows Keep a Changelog; versions follow Semantic Versioning.

## [0.4.0] - unreleased

### Added
- The family contract (docs/verdict-scale.md, "The family block"): `fnbf_schema.family_block(report)` and `fnbf.py family REPORT [--write]` project a report as `bf.verdict/1` (`firewall: "fnbf"`,
  `label: null`, level 0-999, parts as shares of the level, findings, signals, limits). A final report can carry the block under `family`; it is refreshed when the report is saved, dropped from a draft, and
  `validate` refuses a stored block that no longer matches its report. The arithmetic of the level is unchanged: `examples/sample-report.json` is still 824.
- Schema, backward compatible: the optional checks `checks.spread` (trend) and `checks.screenshot`, accepted when present and not part of a new claim skeleton; the manipulation codes
  `SYNTHETIC_MEDIA` and `FAKE_SCREENSHOT`, accepted only when the same claim carries an evidence entry with stance REFUTES and a non-empty excerpt (a PRIMARY source that only supports or gives context does not count); `ai_signals` carry `confidence` and `modality`. A confirmed code counts as any flag (+100, at most 300 per claim).
- `fnbf.py quote find "<words>" --speaker "<public figure or organisation>"` (docs/quotes.md): an offline research plan for a QUOTE claim (normalised words and their fingerprint, exact-phrase and negation queries,
  the order in which to look for the first record, the IFCN fact-checkers last, `fnbf_verify.py quote` for the word-by-word comparison). The attribution status is a suggestion; a private person's words stay context. MCP tool `find_quote`.
- `fnbf.py screenshot IMAGE` (docs/media.md): offline hints for a screenshot (the shape of the name for the platform, look-alike characters, a verification mark in a name, dates and counters that cannot be right, editor or AI tags,
  weak rendering notes), the text from `--ocr-text`, a stored OCR result or the optional OCR child process, a manual reverse-image plan, stored in `checks.screenshot`. No pixel is decoded and nothing leaves the machine. MCP tool `check_screenshot` (the image as base64, never a path).
- Shared modules of the Bullshit Firewall family (docs/modules.md, docs/shared-rules.md), copied byte for byte apart from the `fnbf_` prefix, with their tests, fixtures and rule packs (`scripts/rules`, installed to `share/fnbf/rules`):
  - `fnbf.py trend --posts FILE [--report R --claim ID]` (docs/trend.md): is a topic pushed? Young accounts, synchronised times, text clones, link concentration, look-alike names, entropy of the hours, labelled paid promotion;
    ORGANIC_LIKELY, MIXED or PUSHED_LIKELY with the confidence and the sample size (under 30 posts: low sample, at most MIXED), printed as the first line of the text output. Stored in `checks.spread`; it is context and adds 0 points. MCP tool `analyze_trend`.
  - `fnbf.py guru` (`--text-file`, `--inputs`, `--screenshot`, `--blocklist-format txt|domains|ublock`, `--to-report`): evidence about a course, a coach or a "make money" seller, from text you saved; never financial advice, never a verdict,
    never bought, signed up, logged in, clicked or submitted. The promises it drafts become UNCHECKED claims (G1, G2, ...) that go through the normal verification; the guru signals are not part of the level. MCP tool `analyze_guru` (no path argument).
    The `domains` export is the GBF format byte for byte for valid input; it lists only valid public domain names (no IP literal, empty label, underscore or single-label host; IDNA for non-ASCII names).
  - `fnbf.py deepfake` and MCP `analyze_deepfake`: a skeleton that returns the provenance already read and SKIPPED ("not implemented in 0.4.0") for the pixel and audio detectors. It adds no signal of its own.
  - `fnbf.py doctor` lists the optional tools of the modules. The MCP server now offers 22 tools.
- Tests: the copied tests of the shared modules (run by pytest, and by the unittest suite through `tests/test_shared_modules_pytest.py`), the hash table check and an import scan of the module copies
  (`tests/test_shared_modules.py`), the FNBF wiring (`tests/test_modules.py`), and the tests of the family block, the schema, quote find and the screenshot mode. All offline.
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
- The scale is written as 0-999 everywhere (docs/verdict-scale.md, NOTICE and the docstring of `fnbf_render.py` named a scale ten times too large, a leftover of another tool's scale); text only, the arithmetic did not change.
- One address rule: the research and reader modules fetch through `fnbf_netfetch`, a thin adapter over `fnbf_netguard`. The guard now also refuses every port
  except 80 and 443; the reference fetchers it replaces were looser (ports 8080 and 8443; some mapped and NAT64 forms judged by their embedded IPv4).
- `research fetch` reads robots.txt of the host first, with the policy of `check` (the token `FNBF`, else `*`; 4xx no rules; 5xx or no answer: the page is not
  fetched and the result says "could not check robots.txt, assumed disallowed"; a guard refusal refuses the fetch). `--ignore-robots` is the same explicit opt-in, command line only.
- The request to your own SearXNG instance goes through the address guard like every other fetch. An instance on a private home-network address is
  now refused; `FNBF_SEARXNG_ALLOW_LOCALHOST=1` is the one opt-in, for `localhost` and loopback addresses only, and a redirect from there is never followed.
- Text taken from a page or a checked post that the research glue prints outside a data block (sub-question text, run title, evidence title) is withheld
  when it reads like an instruction to an AI; the judge pack carries its spans only inside data blocks; the gate's own header and abstention tail are
  cut by exact match, so a paragraph of the analyst that starts with the same words is no longer dropped.
- The answer gate says what it did not check. A sentence with no citation, number, date, name or tag keeps the label NON-FACTUAL, but its result now
  has `checked: false` and the flag "not checked: no citation, number, date, name or tag"; the header and the JSON summary count such sentences
  (`unchecked_untagged`) and the text header prints "Not checked (no citation or tag): N." (with a hint to use `--strict-untagged` when N is above
  zero); a gated report adds the counts of its claims and `render` shows the line in English and Polish. Questions, tagged sentences, abstention lines
  and short lines are `checked: false` but are not counted. `--strict-untagged` has a help text on both gate commands, the MCP tool `gate_check` takes
  it as a boolean `strict_untagged` (default false), and the skill's own workflow (SKILL.md) now runs the gate with it and tags opinion and summary
  sentences.

### Fixed
- Answer gate: a number written with a number character (`½`, `²`, `⑩`, `Ⅳ`, as in `CO₂`, `m²`, `U²³⁸`) makes the sentence factual and is compared as one token, exactly as written
  (after NFC only): `10⁸` no longer matches `108` and `2` no longer matches inside `2024`. A short sentence in quotes or brackets is read as the sentence inside.
- Answer gate: the sentence and the span are compared in one view (invisible format characters removed from both, the shared normalisation on both), so the same number written the
  same way always matches (Arabic-Indic digits, full-width digits, `⁸`, also when an invisible character sits inside the span), and a `₂` glued to `10` by an invisible character is `10₂`, not a lone `₂`.
  A question mark inside a quotation that the sentence only reports (`Smith said "why?"`) no longer makes the sentence a question, and a sentence with a name, a number or a date is never exempt as a question.
  The injection scan reads look-alike numeral letters (`ⅬⅬⅯ`) as the letters they are.
- Account check: a sign-in message anywhere in a JSON answer (any key, nested lists) or a redirect to a sign-in path is `LOGIN_REQUIRED` whatever the markers say; a
  positive marker that does not compare the asked name is refused when the rules are loaded; a name-comparing marker is tested before any other test returns, and a marker that names more tests
  holds only when all of them hold. The sign-in message is looked for in the parsed JSON (an escape such as `\u0020` hides it only in the raw text), and a JSON answer that is too large or too deeply nested to be read in full is
  `UNKNOWN` (`ANSWER_TOO_LARGE`), never `EXISTS` or `NOT_FOUND`. The Telegram rule now also needs the name in the page.
- robots.txt is never read through a redirect, by `check`, `research fetch` and the readers: any 3xx answer for it (also to a www. variant or to the same host with another scheme), and an answer that came from another
  address than the one asked, is `ROBOTS_UNCHECKED` and the page is not fetched. A 4xx answer from the address itself still means no rules.
- Readers: an unclosed `<title>` is cut at 200 characters and no longer swallows the text of the page, so a bot-check sentence after it is read.
  The cut only decides what is shown as the title: for a page with an unclosed title the bot-check and sign-in checks (phrases, a password input, the weak words too) run on the whole text of the
  document, title part included, as they do for a short page, and a cut never falls inside a tag. A page with an unclosed title that carries such a phrase or a password input is refused, never read as `OK`.
- Answer gate: hidden characters (format characters, control characters other than whitespace, NUL included, and the combining grapheme joiner U+034F) are removed from the sentence and the span before the
  numbers are read, and a number is one token with its decimal and thousands separators: `10` is never found inside `10857`, `10⁸`, `1½` or `10<zero-width space>857`, also when the digits are full-width.
  The injection scan removes the same characters before its rules run, so `ig<zero-width space>nore previous instructions` is flagged. A question that carries a citation marker, a malformed one included, is judged like any cited sentence.
- Account check: a sign-in message under a JSON key that is written twice is found whichever of the values comes last.
- Readers: every redirect hop of a page and of a feed is checked (address rules, https to http in any case of the scheme, the robots.txt of its own scheme and host) before it is requested; a redirect to an unsupported scheme or to an address with credentials is `BAD_INPUT`; one 60 s deadline covers the robots.txt request and all hops of a page, and the reading proxy has a deadline of its own.
- A robots.txt cut at the read limit is `ROBOTS_UNCHECKED` (its rules are not guessed); one that could not be read because the deadline of the page ran out is not remembered for the next page of that host.
- Address guard: a lookup that could not be completed (timeout, server failure, empty answer) is refused; only a name that definitely does not exist may still be asked of the Internet Archive, never fetched directly or sent to the reading proxy. A host name that cannot be encoded, or a URL with a space, is a malformed URL on every path.
- Fetcher deadline: after the headers of a `Connection: close` answer the connection object no longer holds its socket, so the timer and the shrinking of the read timeout are now bound to the socket remembered when the request was sent; before, a body that stopped sending could wait out the read timeout instead of ending at the deadline.
- Block pages: text inside `noscript` is visible text, a script file name never makes a page a bot check, a 404 stays `NOT_FOUND`, and a bot-check title counts wherever the title sits.
- The size check of an outside tool after its exit covers stderr as well as stdout; the store and the gate read regular files only (a pipe, a device or a folder is refused).
- The help of `research evidence --items` says it takes a path to a JSON file (passing the JSON inline gave "cannot read").
- The OCR stage reports a failed stage instead of "no text": the worker names every frame that raised or came back empty with an engine warning, the time
  budget scales with the number of keyframes (150 s per frame, 600 s to 3 h, `FNBF_OCR_SECONDS_PER_FRAME`), and the report carries `media.stages.ocr` and a
  "STAGE FAILED" limitation. One full run had failed four media tests with "OCR read nothing" and passed on a repeat; the cause of that single run is not
  proven. Measured since: OCR needs about 75 s per frame idle and more than 375 s per frame under heavy CPU competition at the worker's low priority.
- Answer gate and research engine, found by testing against hostile and edge-case input (28 cases, each with a regression test in `tests/test_gate_regressions.py`): a wrong claim
  in a heading, a list item, a fenced or unclosed code block, image alt text, a two-word sentence or a line worded like an abstention is now checked
  like any other sentence; a name no longer matches on its first four letters (`Mark` and `market`); a negation in the passage counts only when it
  negates the same words (clauses are not cut at commas; only the `no` of `no. 4` is exempt); a year-shaped number is a quantity; `1.234` has one
  reading per language; a slash date has one reading (month first in English, day first in Polish and with dots); a figure that cannot be parsed
  can no longer be dropped; `300 K` is kelvin; `5‰` is not `5%`; `two hundred` is 200; cross-unit temperatures are compared with a tolerance; a
  cited span cut inside a word is refused; format characters inside a name are removed before matching and bidirectional overrides are refused.
  Source clustering no longer joins unrelated pages of one publisher or of one IP-range, a canonical link no longer makes a sentence "primary",
  freshness comes from the publication date only, a half-written source folder no longer breaks later fetches, concurrent writes to a run are
  locked, and nested markup past the limit can no longer smuggle a script body into the text. The 16 gate cases the first catch-rate set did not
  contain are now rows of it (README and docs/research.md have the table, including the before/after count).
- Account check and readers, found the same way: a 404 or a Bluesky 400 is `NOT_FOUND` only after its body was checked for a challenge or login
  page; a block phrase in the raw body wins over a presence or absence marker; a truncated body cannot give `NOT_FOUND`; a redirect to another host,
  from https to http, to the site root or to a login path is a failure, not a read; names and DOIs with `.` or `..` segments are refused; a Dailymotion
  id is not an account name; a file that is a symbolic link into the current folder is not accepted as yt-dlp; yt-dlp runs with `--proxy ""` and the
  caption file is fetched through the address guard; `429` inside a video id is not a rate limit.
- `research fetch` sent no `User-Agent` (some sites answered 403): the fetcher now sets the FNBF agent when the caller passes none.
- A refusal raised while a response was being read (a redirect from https to http) was reported as a read error; the fetcher now reports it as a refusal.
- robots.txt follows RFC 9309 in `check`, `research fetch`, the media path and the readers: 4xx means no rules; a 5xx answer, another status or a
  network error means the page is not fetched, and it is reported as `ROBOTS_UNCHECKED` ("could not check robots.txt, assumed disallowed"), a status of its
  own (exit 5), not as the site disallowing the path. The media hint says when robots.txt could not be read. Up to 512,000 bytes of robots.txt are parsed
  (it was 500,000). `--ignore-robots` stays the one explicit opt-in, on the command line only.
- The account check refuses a repeated `--name` (BAD_NAME) or `--purpose` with exit 2 before any request; before, a plain store action kept the last value and
  checked only that name.
- `research fetch --query ... --kind primary` dropped the kind, so the sources it fetched could not be counted as primary by `research gaps`; the kind is
  now passed on.
- A span that starts or ends in the middle of a word was refused with the plain "not found verbatim"; the message now says that its start or end falls
  inside a word and that a span must begin and end on a word boundary.
- Research engine and run store, after a second full read:
  - A redirect during `research fetch` is checked against robots.txt too: to another path of the host (the rules apply to each path) or to another host
    (that host's robots.txt is read). A page that came back from a disallowed or unreadable target is discarded, not stored.
  - A robots.txt that the fetcher refuses without an answer is no answer: the page is not fetched (`ROBOTS_UNCHECKED`). It used to count as allowed. An offline
    set of pages should answer HTTP 404 for robots.txt, which means no rules.
  - Every request for robots.txt is counted (against the fetch budget, on its own counter) and the wall clock is checked before it is made, so a long
    list of new hosts, or `--query` with a high `--limit`, ends at the budget; addresses that need no request cost nothing.
  - `run.json` is changed under the run lock from a fresh read (`RunStore.update_meta`): two processes can no longer roll back each other's ids, counters or
    recorded stop. A new run folder is claimed with an exclusive create of `run.json`, so two creators cannot both win and wipe each other's evidence.
  - A query is recorded in one locked step, its results file first and its record after it; a record without a results file is written again instead of
    failing the same query for good, and the same query run by two processes is recorded once.
  - The injection scan also reads the text the way the quote check does (NFKC, zero-width and soft-hyphen characters removed), so an instruction written
    with a zero-width character or in fullwidth letters is withheld and cannot be cited.
  - Independent sources are counted over origins (`origin_roots`): a copy of a publisher's page on another site and that publisher's other page are one
    origin, as are two pages that declare the same canonical link. A short-link host that redirects to a news site is no longer the publisher: the publisher
    is taken from the URL the text came from.
  - Quotes: a superscript, subscript, circled number or fraction is not folded into plain digits (`1²` is not `12`), and a quote cannot begin or end on
    the apostrophe or hyphen inside a word (`t panic` in `don't panic`, `the well-` in `the well-known`).
  - `research` reads a file named on the command line as at most its cap and only when it is a regular file: a pipe, a device, a link or a folder is
    refused instead of blocking, and `add-text` no longer loads a huge file before cutting it.
- Network and media code:
  - robots.txt errors (a network error, a 5xx answer, another status that is neither 2xx nor 4xx) no longer read as "allowed": the page is not fetched (see
    the robots.txt entry above).
  - A stale `ocr.json` or `transcript.json` from an earlier run is deleted before the worker runs and read only when the run reports success, so an old result
    cannot stand in for a new one.
  - OCR engine warnings logged at startup with no text found now fail the frames and the stage instead of reading as "no text".
  - A redirect from https to http is refused, in the page fetcher and in the shared fetcher; the refusal is no longer swallowed by the generic network-error handler.
  - ExifTool is started with an empty `-config`, so it no longer loads a configuration file from the current folder.
  - The exit status of ffmpeg is checked: old output files are removed before each pass, and a pass that fails or writes nothing marks its stage as failed
    with a "STAGE FAILED" notice.
  - Nested JSON-LD is walked with an explicit stack and a node cap (`MAX_LD_NODES`), so deep nesting can no longer exhaust the interpreter's recursion limit.
  - A host name that cannot be IDNA-encoded is refused instead of raising an unhandled error.
  - A corrupt compressed body raises a fetch error instead of returning the compressed bytes as if they were the page.
  - End tags that belong to start tags dropped past the node cap of the text extractor are ignored, so they cannot close elements that are still open.
  - The `maigret` launcher is looked up in the right order for the platform: the `.cmd` file first on Windows only.
  - When a media tool runs into its time limit on Windows, the whole process tree is ended (the child runs in a job object that is terminated), not only the
    direct child.
- The Windows job object that ends the media tools on a timeout now receives the child before it runs (the child is created suspended, joined, then
  resumed); a grandchild started early could escape the job.
- The answer-gate header no longer says "checked by the supplied judges" when the verdicts cover only some of the sentences that reached G8/G9: it says
  "partially checked", with the counts, and "entailment not checked" when none were answered or none reached G8/G9.
- Readers, account check and fetcher, second reading (each with a regression test):
  - The fetcher ends a call at one overall deadline (60 s) that covers the name lookup, the addresses tried (at most three per host), every redirect and each
    chunk of the body, so a body sent one byte at a time cannot run for hours.
  - The account check sends a request only through the run that already asked for the opt-in, the purpose, one name and the 60 second pause (the one-site
    function refuses any other caller with `GATE_REQUIRED`), refuses a name that is not one plain name before it writes or sends anything, and reads and sets
    the pause under one lock.
  - A rule may put the name in a host name only as its first label (`{name}.example.org`), and a name that would add a host label is an invalid name; a name
    rule is matched against the whole name (`bob.other` no longer passes a rule that has no end anchor).
  - A positive JSON marker has to compare the queried name (the English Wikipedia rule now does); an empty JSON object or `null` is no longer the empty answer
    of GitLab; a redirect to `login.php`, to the front page or to another page of the site, and a page that asks for a sign-in, are no longer read as absence.
  - The source address written into the header of a data block and into `source_url` is one safe token (a space, line break or angle bracket is percent-encoded),
    so an address taken from a feed, a Mastodon or ActivityPub answer, a Wikipedia answer or a GitHub answer cannot end the block early. Counts and flags that an
    answer supplies are integers and booleans or are left out, and every string of an item is cleaned and capped.
  - `web`, `feed` and the archive capture read the robots.txt of the address that answered when it is not the address asked for (a redirect to another path or
    host); a long login or bot-check page is recognised from its title and first 600 characters; `login.php` and `signin.` hosts count as login pages.
  - An address that the guard refuses by its text (loopback, private, link-local, shared or metadata addresses, local names, other ports) is not handed to the
    archive service or to the reader proxy (`REFUSED_BY_GUARD`); a trailing dot no longer hides a local name.
  - A caption download that is blocked, rate-limited or times out is reported as that, not as "no captions"; yt-dlp output goes to temporary files and at most
    6 MB are read back (more is `UPSTREAM_BROKEN`, never a cut document); an out-of-range `x-ratelimit-reset` no longer ends a call with an internal error.
- Research engine, answer gate, readers, account check and fetcher, hardened further (each change has a regression test):
  - The 60 s deadline of the fetcher now holds on real sockets: the socket timeout is shortened to the time left before every connect and every read, a
    watchdog closes a socket that is stuck in the TLS handshake, and a body that stops before its announced length is an error instead of a short page.
    Name lookups are capped (8 at a time) and a lookup that does not answer in time ends the call with `TIMEOUT`.
  - `research fetch` follows a redirect one hop at a time: the target passes the address guard and the robots.txt of its own scheme and host before it is
    requested, and a refused target is never requested. `http` and `https` are different origins, every hop counts as one fetch of the budget, the
    robots.txt requests and the hops of one page share one 60 s deadline, and a robots.txt that was answered by another host is "could not check".
    The fetcher takes `follow_redirects` and `deadline` per call.
  - Run budget: a query slot is taken inside the locked budget step before the search and is not counted again; the same text asked twice records one query;
    `next-round` checks the round limit under the run lock; repairing a query whose results file is missing is not a new run.
  - `clusters.json` is written under the run lock, and `add-text` cuts long input at a safe size.
  - The answer gate counts independent origins with the same rule as `research gaps` (a publisher and a copy of its page on another site are one origin);
    a number written as one character (`½`, `10⁸`, `②`) is a number for the claim check; with `--strict-untagged` a short declarative sentence without a citation is UNSUPPORTED.
  - A page is a bot-check or login wall by its own content, not because a redirect led to it, a script name contains `captcha` or an article title contains
    "Access Denied"; a case it cannot tell stays "cannot tell".
  - Account check: a redirect to the same page with another query is not a read of that name, and a JSON answer that asks for a sign-in is blocked instead of read as absence.
  - A name is resolved once before it is handed to the archive service or the reader proxy, and refused (`REFUSED_BY_GUARD`) when any address is not public or
    the name does not resolve; a malformed address or another scheme is `BAD_INPUT`.
  - yt-dlp is ended while it runs once its output passes the limit (a new small module, `fnbf_proc.py`), so it cannot fill the disk until its time limit.
  - A quote may begin or end beside an en dash or an em dash (they separate words); every look-alike of an apostrophe or hyphen still joins the word.
- A Unix time read from a rate-limit header or from a feed (`reset_utc`, the time of a Hacker News item, the creation time of a Hacker News user) is accepted by its range: a whole number of
  seconds after 1970 and before 2100, converted without the system's own date functions. Before, a far-future header such as `99999999999` was left out on Windows only, because Windows
  refuses dates past the year 3000 while Linux and macOS hold them; now it is left out on every system.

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
