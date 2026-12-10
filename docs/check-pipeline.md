# The check pipeline (Phase 1, text only)

`fnbf.py check <url>` or `fnbf.py check --text "..."` / `--file article.txt` turns one public page, or pasted text, into a draft report.

```
fetch (fnbf_fetch) -> extract (fnbf_extract) -> claim candidates (fnbf_claims) -> draft report (fnbf_schema) -> report.json + report.md
```

Output folder: `$FNBF_HOME/checks/<stamp>_<slug>/` (default `~/.fnbf`) with `report.json`, `report.md` (`--lang en|pl`), `source.txt`
(the text that was read) and `fetch.json` (status log, no page copy).

## Statuses and exit codes

| Status | Exit | Meaning |
|---|---|---|
| OK | 0 | text read; draft report written |
| REFUSED | 2 | not a public http(s) page (other scheme, credentials in the URL, localhost, or an address that is not globally routable: private, loopback, link-local, carrier-grade NAT 100.64.0.0/10, IPv4-mapped, NAT64, 6to4, Teredo). A refusal at the robots.txt step refuses the whole fetch |
| DISALLOWED_BY_ROBOTS | 4 | the site's robots.txt disallows the path for FNBF (or for *); the page is not fetched |
| ROBOTS_UNCHECKED | 5 | robots.txt of the site could not be read (network error, 5xx or another status that is neither 2xx nor 4xx): the page is not fetched, and the report says this is not the site saying no |
| BLOCKED_BY_SITE | 4 | login wall, paywall, CAPTCHA or bot check; no claims are produced and nothing is bypassed |
| UNREACHABLE | 5 | DNS or connection failure, HTTP 4xx/5xx other than the blocking codes, timeout |
| NO_TEXT | 5 | the page has almost no readable text (probably drawn by scripts) |
| NOT_TEXT | 5 | not an HTML or text document (PDF, image, video) |

For every non-OK status the report still exists: no claims, `needs_human: true`, the reason in `scope_note`, and the way forward
in `limitations`: paste the text (`fnbf.py check <url> --file article.txt`) or attach a screenshot.

## Fetching

Plain HTTP GET, no cookies kept, user agent `Mozilla/5.0 (compatible; FNBF/0.3; read-only fact check; +https://github.com/GameOwerMedia/fake-news-bullshit-firewall)`,
3 MB limit, gzip handled, charset from the header or the page. One address guard (`fnbf_netguard.py`) serves every network path: the host is
resolved once, the connection is made to an address that was just checked (so a name that changes its answer cannot redirect it), and every
resolved address must be globally routable. Every redirect hop (at most 5) goes through the same check at connect time, proxy variables from the
environment are ignored, and the video downloader runs behind a loopback proxy that applies the same rule to its own lookups and redirects.

Block detection (heuristics, written to be cautious): HTTP 401, 402, 403, 429 and 451; CAPTCHA widgets and challenge pages
(reCAPTCHA, hCaptcha, Turnstile, "Just a moment...", "verify you are human"); a redirect to a login path; a sign-in form on a short
page; paywall wording or structured data `isAccessibleForFree: false` on a short page. A marker on a long article (a comment form,
a subscription banner below the text) is only noted: the public part was read and the report says so. A false alarm costs a pasted text; a
miss would cost a wrong report, so the detector leans towards blocking.

## robots.txt (respected by default)

Before the page, FNBF reads `/robots.txt` of the host and obeys the rules for the token `FNBF` (else `*`). A 2xx answer: the rules apply; a 4xx
answer: there are no rules (RFC 9309 §2.3.1.3); a 5xx answer, another non-2xx/4xx status, or a network error: assumed disallowed (RFC 9309
§2.3.1.4), so the page is not fetched and it ends in ROBOTS_UNCHECKED ("could not check robots.txt, assumed disallowed", never reported as "the site disallows"); a refusal by the address guard is not a network error: the whole
fetch is REFUSED. A
disallowed path ends in DISALLOWED_BY_ROBOTS: no page fetch and no archive copy (the same for ROBOTS_UNCHECKED). Only the first 512,000 bytes of robots.txt are read (RFC 9309 asks for at least 500 KiB). `--ignore-robots` is an explicit opt-in for one run (for
example when the publisher has allowed it); the report says robots.txt was not consulted. It never covers logins, paywalls or CAPTCHAs.
Pasted text (`--text`, `--file`) involves no fetch, so robots.txt does not apply. Search and data APIs (Phase 2) are called through their
published APIs, which are meant for programs.

## Archive fallback (opt-in, read-only)

`--archive` lets FNBF ask the Wayback Machine availability API for a public capture, **only** when the live page is gone or down (HTTP 404,
410, 5xx, timeout, DNS failure). A blocked page (login, paywall, CAPTCHA, bot check) is never sent to an archive: that would be a way
around the block. The report says the text comes from a capture and gives its timestamp. The lookup sends the page address to the
archive, which is why it is off by default.

## Extraction

A readability-style pass in plain stdlib: drop scripts, forms, navigation, hidden and boilerplate-looking elements; score containers by
their paragraphs and link density; keep block text. Metadata comes from Open Graph and standard meta tags, JSON-LD and `<time>`: title,
author, published and modified dates, site, canonical URL, language. It is a heuristic, so `source.txt` keeps what was read.

## Claim selection

The headline is claim C1 (centrality 3). Then, per sentence of the extracted text: a type guess (FACT, OPINION, PREDICTION, QUESTION; SATIRE only
from the source), a score for what is checkable (quotes 3, numbers 2, dates 2, media 2, named entities up to 3, early paragraphs +2), and the
top `--max-claims` (default 20) are kept in document order, with at most a quarter labelled as opinions or predictions. Each claim carries its
`extraction` hints (checkable parts, split suggestion, instruction-like text).

Every FACT claim starts as `UNCHECKED` with LOW confidence and no evidence. The report is a **draft**: the BULLSHIT LEVEL reads "n/a" until
claims have verdicts, `validate` accepts it, `validate --final` does not. Researching the claims is SKILL.md steps 4 to 7.

## Not in this phase

Video and audio go to the media pipeline (docs/media.md); images from posts are not read yet; search and fact-checker lookup are in
docs/evidence.md; `--stealth`
(accepted, noted in the report, not implemented; it would never cover logins, paywalls or CAPTCHAs).
