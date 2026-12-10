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
sandbox ffmpeg, yt-dlp or the OCR and speech models, which parse untrusted media. Your own search instance (`FNBF_SEARXNG_URL`) is reached through the same address guard as every other fetch: an instance on a public address works, and an instance on a private home-network address (192.168.x.x, 10.x.x.x, a name that resolves there) is **refused**. The only exception is an explicit opt-in, `FNBF_SEARXNG_ALLOW_LOCALHOST=1`, and it covers the name `localhost` and loopback addresses (127.0.0.0/8, ::1) only: FNBF then connects to that address on your own machine, with no proxy, and a redirect from it is never followed (the redirect target goes back through the guard, which refuses loopback and every other non-public address). The opt-in does not open private network addresses. If your SearXNG runs on another machine of your home network, publish it under a public name, forward it to loopback (for example with an SSH tunnel) or hand the results to `research results` yourself. `robots.txt` is read by every command that fetches a web page (`check`, `read web`, `read feed`, `research fetch`): the rules for the token `FNBF`, else `*`, apply, and a refusal by the address guard at the robots step refuses the whole fetch. `--ignore-robots` is an explicit opt-out of one run on `check` and `research fetch` only (command line only, never offered over MCP; `read` has none); the readers of documented public APIs (`read github`, `handle`, and so on) do not read it. The policy is RFC 9309 and is the same for all of them: a 2xx answer applies the rules, a 4xx answer means no rules, and a 5xx answer, any other status or a network error means the page is **not** fetched (assumed disallowed). That outcome is reported as `ROBOTS_UNCHECKED` ("could not check robots.txt"), never as "the site disallows", which is `DISALLOWED_BY_ROBOTS`. Only the first 512,000 bytes of robots.txt are parsed. The answer gate and the readers do not make a source true: see docs/research.md. Run `check` on unknown media in a container or a throw-away
account if that matters to you.
