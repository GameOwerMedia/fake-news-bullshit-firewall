# Security policy

## Scope

This repository holds a skill for AI agents (instructions for the model) and Python scripts. The scripts run offline checks on text
and reports, and they also fetch public web pages and media (`check`), call external programs (ffmpeg, ffprobe, yt-dlp and optional
tools such as exiftool), call public search and data APIs (`evidence`), store fetched pages in a run folder and read public sources (`research`, `read`), check one account name on one named site on request (`handle`), and can start a stdio MCP server.

Relevant reports include:

- any way the engine could execute code taken from a fetched page, a report or a source file;
- the skill instructions allowing the model to log in, use cookies, bypass a paywall or CAPTCHA, or locate private individuals;
- prompt injection: fetched content is untrusted data and the skill says never to follow instructions found in it. A reproducible
  way to make the model act on such text (run a command, change a verdict) is in scope;
- the engine fetching a non-http(s) URL, an address that is not globally routable (private, loopback, link-local, carrier-grade NAT, tunnel
  forms), or an unbounded response; any path that skips the shared address guard (`fnbf_netguard.py`), including redirects, robots.txt,
  the video downloader and DNS rebinding;
- a new network path in `research`, `read`, `handle` or the MCP tools that does not go through the shared guard, a run folder chosen by a caller of the MCP server, the account check reachable over MCP, a way to run it in batch, unattended or without the acknowledgement flag, or the third-party reader proxy used without its explicit flag;
- text from a fetched page turning into live markup (an image, a link, HTML or a heading) in `report.md`;
- a crash with a raw traceback, or unbounded time or memory, on hostile input (deeply nested markup, huge or malformed JSON);
- an external program started with an address or file name it should not accept (option injection, a local file or a playlist read as if
  it were a public video);
- secrets or configuration values ending up in the state directory or the output.

A weak heuristic (for example a missed opinion cue) is a limitation, not a vulnerability; open a normal issue with an inert example.

## Reporting

Report privately through GitHub private vulnerability reporting:
https://github.com/GameOwerMedia/fake-news-bullshit-firewall/security/advisories/new
Do not open a public issue for a vulnerability. Do not send secrets or exploit code in the first
report; describe the issue and wait for a reply. You can expect a first response within 7 days.

## Supported versions

Only the latest release receives fixes.

## Known limits

The address guard stops the engine from contacting internal addresses; it does not make the content it fetches trustworthy, and it does not
sandbox ffmpeg, yt-dlp or the OCR and speech models, which parse untrusted media. The one fetch that is not held to the public-address rule is the request to the user's own SearXNG instance (`FNBF_SEARXNG_URL`), because such an instance usually lives on localhost or a local network; it is that exact URL, with no redirect and no proxy. The answer gate and the readers do not make a source true: see docs/research.md. Run `check` on unknown media in a container or a throw-away
account if that matters to you.
