# Verdict scale

Every claim has a **type**. Only FACT claims receive a verdict about truth; the other types are labelled.

## Claim types

| Type | Meaning | Verdict |
|---|---|---|
| FACT | Can in principle be shown true or false by evidence | one of the verdicts below |
| OPINION | An evaluation or preference ("the worst mayor ever") | NOT_A_CLAIM |
| PREDICTION | About the future ("the bridge will collapse") | NOT_A_CLAIM; check the factual premise as its own FACT claim |
| SATIRE | Parody or humour; note whether it was taken as news | NOT_A_CLAIM; if it is spread as news, the claim "this happened" is a FACT and is FALSE |
| QUESTION | A rhetorical or real question | NOT_A_CLAIM; check what it implies as a FACT claim |

An opinion is never "false". The validator rejects any verdict other than NOT_A_CLAIM on a non-FACT claim,
and NOT_A_CLAIM on a FACT claim.

## Verdicts for FACT claims

| Verdict | Use when |
|---|---|
| TRUE | Accurate and nothing material is missing |
| MOSTLY_TRUE | Accurate on the point that matters; a minor error or imprecision (for example rounding) |
| MIXED | Substantial parts are true and substantial parts are false |
| MISLEADING | Literally accurate, or partly so, but framing, omission, baseline or timing creates a wrong impression |
| MOSTLY_FALSE | A grain of truth, but the core of the claim is wrong |
| FALSE | Contradicted by the evidence, or fabricated |
| UNVERIFIABLE | A documented search could neither confirm nor refute it; say what would settle it |
| UNREACHABLE | The source is behind a login, a paywall or a CAPTCHA, deleted, or region-locked, so it could not be read |
| UNCHECKED | Draft state only: the pipeline extracted the claim, nobody has researched it yet. Not a judgement. Confidence must be LOW; `validate --final` rejects it |

Rules of thumb:
- A true event with a false date, place or caption is a claim about the date, place or caption: FALSE, with RECYCLED_MEDIA
  or FALSE_DATE as the manipulation flag. Split "it happened" from "it happened now, here".
- A real quote with its meaning reversed by cutting is not TRUE. Judge the claim as made ("X said we will close
  every school"), and flag OUT_OF_CONTEXT_QUOTE.
- Never use UNVERIFIABLE to avoid a hard call when evidence exists; never use FALSE because nothing was found.
- AI generation is not a verdict. "The image was generated" is a hypothesis; the verdict is about what the
  claim says about the image. AI signals are listed as evidence next to the claim (`ai_signals`).

## Confidence

Confidence says how much the *evidence* supports the verdict, not how strongly the claim is worded.

| Level | Requires |
|---|---|
| HIGH | A PRIMARY source directly on point, or at least two independent origins; no unresolved contradiction; the relevant provenance checks were run |
| MEDIUM | Good evidence, but one secondary origin only, a definitional ambiguity, or a relevant check not run |
| LOW | Thin, indirect or conflicting evidence; the verdict is provisional |

The validator enforces: a decisive verdict needs at least one evidence entry and a rationale; HIGH needs a
PRIMARY source or two independent origins; UNVERIFIABLE cannot be HIGH. Independent origins are counted by
publisher or an explicit `origin` label, never by number of links. `fnbf_verify.py check` clusters syndicated
copies, near-duplicates and re-reports as one origin.

## BULLSHIT LEVEL

A meme summary in the spirit of the sibling AI Influencer Bullshit Firewall (the whole Bullshit Firewall family uses one scale, 0 to 999), built from named parts, never
the verdict itself. Per FACT claim:

QUOTE claims (attributed quotations) use the same verdicts, applied to the attribution and the context: TRUE means
the person said these words in this sense; FALSE means they did not say them (or someone else did); MISLEADING means real words used
out of context. Their `attribution.status` is one of CONFIRMED, WRONG_SPEAKER, ALTERED, OUT_OF_CONTEXT, NOT_FOUND, UNCLEAR.
QUOTE claims count in the BULLSHIT LEVEL like FACT claims, except quotes kept as **context only** (`context_only: true`): the words of
a private person (a witness, relative, resident) are context for the story, get NOT_A_CLAIM, are not searched and add nothing to the level.
Public figures and organisations are judged.

| Verdict | Points (0-1000) |
|---|---|
| TRUE | 0 |
| MOSTLY_TRUE | 100 |
| UNREACHABLE | 0 (counted separately, could not be judged) |
| UNVERIFIABLE | 250 |
| MIXED | 450 |
| MISLEADING | 650 |
| MOSTLY_FALSE | 750 |
| FALSE | 1000 |

Each distinct manipulation flag adds 100 points (at most 300 per claim, and the claim never exceeds 1000). Two of the 17 codes,
SYNTHETIC_MEDIA and FAKE_SCREENSHOT, count like every other flag once the analyst has confirmed them (see docs/manipulation-patterns.md); `validate` accepts them only with an evidence entry of the same claim that has stance REFUTES and a non-empty excerpt.
Claims are weighted by centrality (1-3). Level = round(999 x weighted points / (1000 x total weight)). Opinions,
predictions, satire and questions add nothing. UNCHECKED claims leave the arithmetic. While no FACT claim has a verdict the level is shown as "n/a", never as 0, and a
report with some UNCHECKED claims says how many are still open. The rendered
report lists every part so the number can be audited. `fnbf.py level report.json` prints it.

Not in the arithmetic, on purpose: AI-generation signals (`ai_signals`) are evidence next to a claim and add no points of their own;
a spread (trend) result in `checks.spread` is context and adds 0 points, because a claim that is pushed hard can still be true; screenshot
hints in `checks.screenshot` are aids for a human and add nothing. Only what the analyst confirms (a verdict, a flag) moves the level.

## The family block

The whole family reads one scale (0-999) and one projection of a finished report, `bf.verdict/1`. `fnbf.py family report.json` prints it
for FNBF: `firewall: "fnbf"`, `label: null` (FNBF has no bands), `level` and `max` (999), `status` (OK, PARTIAL, BLOCKED_BY_SITE,
UNREACHABLE, SKIPPED), `parts` (one per judged claim: its share of the level, adding up to the level exactly), `findings` (one per claim, with
its evidence and its manipulation flags written into the rationale), `signals` (AI signals, a spread result, screenshot hints, each with a
`confidence` from 0 to 1 or `null` when the tool gave none, and a `modality` of `text` or `media`) and `limits`. `--write` stores it in the
report under `family`; `validate` refuses a stored block that no longer matches its report. See docs/shared-rules.md.
