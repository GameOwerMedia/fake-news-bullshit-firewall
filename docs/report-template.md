# Report template

The report is a JSON object (`fnbf.report/1`, checked by `fnbf.py validate`) rendered to markdown by
`fnbf.py render`. `examples/sample-report.json` and `examples/sample-report.md` show a complete fictional one.
`fnbf.py template` prints an empty skeleton.

## Fields

| Field | Required | Notes |
|---|---|---|
| `schema_version` | yes | `fnbf.report/1` |
| `subject` | yes | `title` or `url`, `type` (article, post, video, image, audio, statement, other), `author`, `published`, `language`, `retrieved` |
| `scope_note` | no | what was and was not examined |
| `claims[]` | yes | see below |
| `limitations[]` | no, but fill it | unreachable sources, missing tools, unchecked parts |
| `needs_human` | no | true when a person should decide before the report is used |
| `family` | no | the `bf.verdict/1` projection for the other tools of the family; written by `fnbf.py family REPORT --write`, refused by `validate` when it no longer matches the report |

## Claim

| Field | Notes |
|---|---|
| `id` | short, unique (`C1`) |
| `text` | the atomic claim, standing alone |
| `quote`, `location` | the exact words and where they are (paragraph, timestamp, image number) |
| `claim_type` | FACT, OPINION, PREDICTION, SATIRE, QUESTION |
| `centrality` | 1-3 |
| `verdict`, `confidence` | see docs/verdict-scale.md |
| `rationale` | one to three sentences naming the deciding evidence |
| `evidence[]` | `url` (http or https), `source_type` (PRIMARY, SECONDARY, FACT_CHECK, TERTIARY, SOCIAL), `stance` (SUPPORTS, REFUTES, CONTEXT, NEUTRAL), `accessed` (YYYY-MM-DD), optional `title`, `publisher`, `origin`, `published`, `excerpt` |
| `checks` | `quote`, `numbers`, `dates`, `context`, `media`, each `{status: PASS/FAIL/PARTIAL/NOT_RUN/N/A, note}`. Optional (0.4.0): `spread` (the trend check of `fnbf.py trend`, with `band`: ORGANIC_LIKELY, MIXED or PUSHED_LIKELY; context only, 0 points) and `screenshot` (the hints of `fnbf.py screenshot`, in `hints`; aids for a human) |
| `manipulation[]` | codes from docs/manipulation-patterns.md; `SYNTHETIC_MEDIA` and `FAKE_SCREENSHOT` need an `evidence[]` entry of the same claim with stance `REFUTES` and a non-empty `excerpt` |
| `fact_checkers[]` | `org`, `url`, `rating`, `ifcn_signatory` (yes, no, unknown), `date` |
| `attribution` | QUOTE claims: speaker, verb, resolved, status (CONFIRMED, WRONG_SPEAKER, ALTERED, OUT_OF_CONTEXT, NOT_FOUND, UNCLEAR), original_source |
| `leads[]`, `lead_summary` | search hits from `fnbf.py evidence` (docs/evidence.md): provider, kind, source_type, url, title, rating, ifcn_signatory, origin. Not evidence |
| `cross_exam` | two-judge result (docs/cross-exam.md): judges with model families, agreement, rule, contested flags |
| `extraction` | set by `fnbf.py check`: type guess, score, checkable parts, split and instruction-like hints. Hints only, never evidence |
| `ai_signals[]` | `signal`, optional `tool`, `score`, `note`, and (0.4.0) `confidence` (a number from 0 to 1) and `modality` (`text` or `media`). Evidence only: no verdict or label allowed |

## Rendered layout

1. Title, subject, links.
2. **BULLSHIT LEVEL: N / 999** with the sentence that it is a meme scale, not a verdict.
3. Summary table: claim, type, verdict, confidence. Opinions show "NOT_A_CLAIM (labelled, not judged)".
4. Per claim: verdict and confidence, quote and location, rationale, evidence links with origin count,
   checks, manipulation flags, fact-checkers, AI signals (evidence, not a verdict).
5. Level parts (every number auditable), then limitations.

Answer in the user's language (`--lang en` or `--lang pl`).
