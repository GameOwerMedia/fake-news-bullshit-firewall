# The account-name check (`handle`)

`fnbf.py handle check --name NAME --site github --purpose "..." --acknowledge-opt-in`

It answers one narrow question: **does an account with this exact name exist on this named public site?** The answer is evidence
for one specific public claim, for example "the post says the maintainer is `fixtureowl` on GitHub". It is **not a people search**
and never says who runs an account. The fixed sentence is:

> An account named X exists on S at U, checked at T (UTC) by method M. This does not say who runs it.

Only `EXISTS` prints the "exists" wording. A `NOT_FOUND` sentence says the site gave its documented "no such account" answer and that this
does not prove that no such account exists anywhere.

## The rules of use (in code, not only in this text)

- **Opt-in per call.** `--acknowledge-opt-in` is required on every call; there is no setting that turns it on for you.
- **One name per call.** Lists, commas, spaces, wildcards, `{}` patterns, e-mail addresses, paths and file names are refused. Never in batch.
- **A stated purpose** of 12 to 300 characters, kept only in the report. A purpose that asks for "everything", a "dossier", "who is behind",
  a "home address", "unmask", "stalk" and the like is refused.
- **Never scheduled, never unattended.** Refused when a CI variable is set (`CI`, `GITHUB_ACTIONS`, `TF_BUILD`, `JENKINS_URL` and others).
  Two checks in one process must be 60 seconds apart.
- **No fan-out.** Sites are named explicitly, at most 8 per run; there is no "all" and no wildcard. One request per site, no retries, sequential,
  2 seconds between requests to one host.
- **The gates hold on every path.** The probe is sent only inside `check_username` or the rule self-test, which ask for the opt-in, the purpose,
  one name and the 60 second pause first; the one-site function refuses any other caller (`GATE_REQUIRED`) and any name that is not one plain name, and the
  pause is checked and set under one lock.
- **The name cannot choose where the request goes.** A name is matched against the whole of the site's name rule, and a rule may put the name in a host
  only as its first label (`{name}.example.org`); a dot in a name never turns into a second host label.
- **Stop on the first refusal.** The run stops at the first `BLOCKED`; the other sites are reported `SKIPPED_AFTER_BLOCK`.
- **Evidence about a name on a site, never an identity claim.** The same name on another site proves nothing about who owns either account.
  Use it to test a claim ("the post says this is the project's account"), not to find a person.
- **No private persons.** The skill's rule stands: check the accounts a public claim names, of public figures or organisations. Do not run it
  to find the accounts of a private individual.
- **Not configurable into misuse.** There is no proxy, Tor, batch, file input, schedule or user-agent parameter, in the code or on the command
  line. The rule file is read once, never written, never updated over the network.
- **Not over MCP.** The tool server does not expose this check.

## Five states

| State | Meaning |
|---|---|
| `EXISTS` | The site answered with its own positive marker for this exact name. Status 200 alone is never enough. |
| `NOT_FOUND` | The site gave its documented absence signal. |
| `INVALID_NAME` | The name cannot exist there (it fails the whole of the site's name rule, or would change the host of the address). No request is made. |
| `BLOCKED` | 401, 403, 407, 429, 451, 999, a redirect to a login page (also `login.php`), a page, or a JSON answer (any key, nested lists included), that asks the visitor to sign in, whatever the markers say, a consent wall or a challenge page. Never read as absence. |
| `UNKNOWN` | Anything else: timeout, 5xx, odd page, conflicting signals, no positive marker, a redirect to the front page, to another page of the site or to the same page with another query, an empty JSON answer that is not the documented empty list, a refused address, or "cannot be checked without login" (with the reason). |

Exit codes: 0 every site gave a definite state; 3 a report was produced but some site was `BLOCKED` or `UNKNOWN`; 2 refused or bad usage; 4 internal error.

## Platforms (rule dates)

The rules in `data/fnbf_handles_rules.json` are our own, written from observation of each site's public behaviour. No rule or data file
of another project was copied (see NOTICE). They are pinned to the release and never downloaded at run time. A rule was shipped only after
a by-hand self-test (a name that certainly exists gave `EXISTS`, a random name gave `NOT_FOUND`); that proves the rule was right on the
date shown, from one network address, and nothing about later. `fnbf.py handle doctor` warns when a rule is older than 180 days.

A rule whose positive marker only says that something is there (a field exists or is not empty, or a text appears) without comparing the name that was
asked about is refused when the rules are loaded, also inside `any_of` and `all_of`, unless another member of the same `all_of` group compares the name.
A marker that compares the name (`equals_name`, or `equals` or `contains` holding `{name}`) is tested before any other test of the marker, and its failure ends the marker as no match;
a marker that names more tests (`exists`, `non_empty`, `contains`) holds only when all of them hold.
A sign-in message is looked for in the parsed JSON, in every key and every string value, after the parser has decoded the escapes. The walk has limits on the number of values and on
the depth; an answer that the walk could not read to its end is `UNKNOWN` (`JSON_NOT_READ_TO_THE_END`), never `EXISTS` or `NOT_FOUND`. A body that cannot be parsed is read as text.

### Checkable (17)

| Site | Id | Kind | Verified |
|---|---|---|---|
| GitHub | `github` | user or organisation | 2026-12-10 |
| GitLab (gitlab.com) | `gitlab` | user | 2026-12-10 |
| Hugging Face | `huggingface` | user or organisation | 2026-12-10 |
| Bluesky (full handle) | `bluesky` | handle | 2026-12-10 |
| Mastodon (mastodon.social) | `mastodon-social` | account on one instance | 2026-12-10 |
| Hacker News | `hackernews` | user | 2026-12-10 |
| English Wikipedia | `wikipedia-en` | local user account | 2026-12-10 |
| Docker Hub | `dockerhub` | user or organisation | 2026-12-10 |
| Codeberg | `codeberg` | user or organisation | 2026-12-10 |
| Telegram (public t.me page) | `telegram` | public user, channel or group name | 2026-12-10 |
| Gravatar | `gravatar` | profile name | 2026-12-10 |
| Bitbucket (workspace name) | `bitbucket` | workspace of a user or team | 2026-12-10 |
| Lichess | `lichess` | user | 2026-12-10 |
| Substack (publication address) | `substack` | publication sub-domain | 2026-12-10 |
| RubyGems | `rubygems` | profile handle | 2026-12-10 |
| Dailymotion | `dailymotion` | user | 2026-12-10 |
| Mixcloud | `mixcloud` | user | 2026-12-10 |

### Cannot be checked without a login (14): `UNKNOWN` with the reason, no request is made

| Site | Id | Code | Observed | Date |
|---|---|---|---|---|
| Instagram | `instagram` | SCRIPT_SHELL | a logged-out request for a random name answered HTTP 200 with the same script-rendered shell page that an account gets, so the page cannot tell a free name from a taken one | 2026-12-10 |
| X (Twitter) | `x` | SCRIPT_SHELL | the site serves a script-rendered application shell to a logged-out client; an existing account could not be told from a free name without running scripts or logging in | 2026-12-10 |
| Facebook | `facebook` | LOGIN_WALL | a logged-out request was redirected to the login page | 2026-12-10 |
| LinkedIn | `linkedin` | BOT_BLOCK | a logged-out request got the non-standard HTTP 999 block answer | 2026-12-10 |
| TikTok | `tiktok` | SCRIPT_SHELL | a logged-out request for a random name answered HTTP 200 with a script-rendered shell | 2026-12-10 |
| Threads | `threads` | LOGIN_WALL | a logged-out request was redirected to the login page | 2026-12-10 |
| Reddit | `reddit` | BOT_BLOCK | logged-out requests to the public JSON profile endpoint got an HTTP 403 block page for every name, existing or not | 2026-12-10 |
| Twitch | `twitch` | SCRIPT_SHELL | the channel page answers HTTP 200 with a script-rendered shell; the official API needs an application key | 2026-12-10 |
| YouTube | `youtube` | CONSENT_WALL | a logged-out request for the platform's own channel page returned an interstitial instead of the channel page, so no positive marker could be read | 2026-12-10 |
| Medium | `medium` | BOT_BLOCK | a logged-out request got an HTTP 403 browser check | 2026-12-10 |
| Product Hunt | `producthunt` | BOT_BLOCK | a logged-out request got an HTTP 403 browser challenge | 2026-12-10 |
| Pinterest | `pinterest` | SCRIPT_SHELL | a taken name and a random name both answered HTTP 200 with a script-rendered page | 2026-12-10 |
| Tumblr | `tumblr` | BOT_BLOCK | a logged-out request got an HTTP 403 browser check | 2026-12-10 |
| Vimeo | `vimeo` | BOT_BLOCK | a logged-out request got an HTTP 403 CAPTCHA challenge | 2026-12-10 |

Not built, on purpose: a catalogue of hundreds of sites; name permutations; e-mail or phone lookup; an "all sites" mode; adult sites;
proxy, Tor, retries, user-agent rotation, scheduling; sites whose only workable check needs a login, a key or a headless browser.

## What leaves the machine

One GET to the named site per site, to the address in the table above (profile or API address), with the FNBF user agent and no cookies.
The name you typed goes to that site and nowhere else. The purpose text is not sent anywhere; it is written into the report.

## Commands

```
fnbf.py handle sites [--format text]      # offline: the sites, states and dates
fnbf.py handle doctor                     # offline: the rule file is valid, stale dates, CI or proxy variables present
fnbf.py handle check --name NAME --site github --site gitlab --purpose "verify the account named in post 123" --acknowledge-opt-in [--format text]
```

## Terms of service and data protection, in plain words

An account name can be personal data. This check reads only what a site serves to any visitor, makes one request per site, and stores the
name you gave and the answer, in the report, on your machine. It is meant for a single claim, on request, not for building a profile. You are
responsible for having a lawful reason to run it. A site's terms may restrict automated access: the rules use the site's documented public
API where there is one, and are not a promise that a request is allowed. If a site answers with a block or a login wall, FNBF stops; it never works
around it. This is a description of how the tool behaves, not legal advice.
