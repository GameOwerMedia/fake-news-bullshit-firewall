# Trend: is a topic or a post being pushed? (TBF)

`fnbf.py trend` answers one question about a wave of posts: does the spread look organic, mixed or pushed? It is **context for a claim, not a verdict about it**.
A pushed claim can be true (a real event is also pushed by interested parties), and an organic wave can carry a falsehood. For that reason the spread adds
**0 points** to the BULLSHIT LEVEL (docs/verdict-scale.md) and is never a reason to call a claim false.

The code is the shared `trend` module of the Bullshit Firewall family (docs/shared-rules.md), copied here as `fnbf_trend.py`; the thresholds are in
`scripts/rules/trend.json`. It is offline, standard library only, and reads only the posts you give it.

## What you give it

Public posts you collected yourself from public pages (never behind a login; docs/readers.md lists the public readers). A JSON file with a list of posts, or an
object `{"posts": [...], "accounts": [...], "now": "2026-12-01T09:00:00Z"}`:

| field | meaning |
|---|---|
| `id`, `platform`, `url` | any labels; kept as given |
| `handle` | the account name as shown; used for clusters and counts, never printed as a verdict about a person |
| `time` | ISO 8601 time of the post |
| `text` | the text of the post (cut at 2000 characters) |
| `links` | the external links in the post (at most 20) |
| `account_age_days` or `account_created` | the age of the account when it is public on the profile |
| `paid` | true when the post is labelled as paid promotion |

`accounts` (optional) lists `{handle, age_days | created}` when you read the ages from public profiles. `now` is the moment the ages are counted to;
without it the latest post is used, so the same input always gives the same answer. At most 1000 posts (the clone check compares every pair).

```
python skills/fake-news-bullshit-firewall/scripts/fnbf.py trend --posts posts.json
python skills/fake-news-bullshit-firewall/scripts/fnbf.py trend --posts posts.json --report report.json --claim C1   # store in checks.spread of claim C1
```

The text output starts with the answer, for example `answer: PUSHED_LIKELY (confidence 0.995), sample of 40 posts from 40 accounts; context for the claim, not a verdict, 0 points`
(`ORGANIC_LIKELY`, `MIXED` or `PUSHED_LIKELY`; a small sample adds `LOW SAMPLE (at most MIXED)`), and then lists each signal, the leads and the limits. `--json` prints the whole result
(`data.label`, `data.pushed_confidence`, `data.sample`).

## What it checks

Young accounts (under 30 days, where the age is known), posts synchronised inside 15 minutes, near-identical texts from different accounts (word 4-shingles,
Jaccard 0.7), concentration on one link or domain (platform domains and shorteners excluded), clusters of look-alike account names, the entropy of the hours of
the day, and labelled paid promotion (a disclosed promotion is not a deception: it says the push was paid for). Each hit is a signal with a confidence;
the confidences are combined as `1 - product(1 - c)`. The label is **ORGANIC_LIKELY** below 0.35, **MIXED** from 0.35 and **PUSHED_LIKELY** from 0.70.

**Sample size.** Under 30 posts the result says "low sample", every confidence is capped at 0.60 and the label is at most MIXED. The output always names the number
of posts and accounts. The earliest post of the sample is shown as the likely source, as information only: it is not necessarily the origin.

## What goes into the report

With `--report R --claim ID` the result is stored in `checks.spread` of that claim (an optional check; claims do not carry it until you add it):

```json
"spread": {"status": "FAIL", "band": "PUSHED_LIKELY", "confidence": 0.99, "note": "...", "sample": {"posts": 40, "accounts": 40, "low_sample": false},
           "metrics": {}, "signals": [{"kind": "TREND_SYNCHRONISED", "confidence": 0.7, "evidence": ["..."]}], "limits": ["..."]}
```

The status is how the spread check came out, not whether the claim is true: PASS organic, PARTIAL mixed or low sample, FAIL pushed, NOT_RUN when the module did
not run. `render` shows the band and the sample; `fnbf.py family` projects it as the signal `SPREAD_<band>` (no confidence of its own, 0 points) followed by the
module's own signals, all marked "context only". The MCP tool `analyze_trend` takes the same posts and returns the result and the `spread_check` object.

## Limits

- Only the posts given were read: a topic can be pushed where nobody looked, and an organic wave can look pushed (one event, many real people).
- No account is named as guilty and no list of accounts is produced for blocking. Handles appear only as examples inside the evidence of a signal.
- Ages and times come from what you collected; a wrong age gives a wrong signal. Say how you collected the posts in the report.
- It never fetches anything. Collecting the posts is your step, under the hard rules of SKILL.md (public pages only, no login, no bypass).
