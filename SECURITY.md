# Security policy

## Scope

This repository holds a skill for AI agents (instructions for the model) and Python scripts that run offline checks on text
and reports. The planned phases add fetching of public web pages (docs/ROADMAP.md).

Relevant reports include:

- any way the engine could execute code taken from a fetched page, a report or a source file;
- the skill instructions allowing the model to log in, use cookies, bypass a paywall or CAPTCHA, or locate private individuals;
- prompt injection: fetched content is untrusted data and the skill says never to follow instructions found in it. A reproducible
  way to make the model act on such text (run a command, change a verdict) is in scope;
- the engine fetching a non-http(s) URL, a private or loopback address, or an unbounded response;
- secrets or configuration values ending up in the state directory or the output.

A weak heuristic (for example a missed opinion cue) is a limitation, not a vulnerability; open a normal issue with an inert example.

## Reporting

Report privately through GitHub private vulnerability reporting:
https://github.com/GameOwerMedia/fake-news-bullshit-firewall/security/advisories/new
Do not open a public issue for a vulnerability. Do not send secrets or exploit code in the first
report; describe the issue and wait for a reply. You can expect a first response within 7 days.

## Supported versions

Only the latest release receives fixes.
