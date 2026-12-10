# FNBF report: Acme Town: bridge, schools and a flood photo (fictional sample post)

- Subject: post
- url: `https://example.com/posts/acme-town-sample`
- author: @acme_watch (fictional)
- published: 2026-03-04
- retrieved: 2026-03-05
- language: en

**BULLSHIT LEVEL: 824 / 999** (a meme scale built from the parts below; it is not a verdict and opinions never count)

Fictional demonstration data. Every person, organisation and URL is invented and uses reserved example domains.

## Summary

| # | Claim | Type | Verdict | Confidence |
|---|---|---|---|---|
| C1 | Mayor Jane Roe said the town will close every school in the district by 2027. | FACT | FALSE | HIGH |
| C2 | The town spent 4.2 million on the new bridge. | FACT | MOSTLY_TRUE | HIGH |
| C3 | The bridge spending is up 300% from last year. | FACT | MISLEADING | MEDIUM |
| C4 | The attached photo shows the flooded main street yesterday. | FACT | FALSE | HIGH |
| C5 | This mayor is the worst Acme Town has ever had. | OPINION | NOT_A_CLAIM (labelled, not judged) | HIGH |
| C6 | The bridge will collapse within five years. | PREDICTION | NOT_A_CLAIM (labelled, not judged) | HIGH |

## Claims

### C1: Mayor Jane Roe said the town will close every school in the district by 2027.

- Type: FACT; Verdict: **FALSE**; Confidence: HIGH
- quote: "we will close every school in the district by 2027" (post, sentence 1)
- Rationale: The council transcript contains the words, inside a sentence that denies them: the mayor was quoting a rumour in order to reject it.
- Evidence (independent origins: 1):
  - [PRIMARY / REFUTES] Council meeting transcript, 28 Feb 2026 (`https://example.com/council/transcript-2026-02-28`) (accessed 2026-03-05): "Rumours say we will close every school in the district by 2027. That is false. No school will close."
- Checks: quote FAIL (words exist, meaning inverted); context FAIL (the denial was cut off); numbers N/A; dates PASS (meeting date matches the post's claim of a recent speech); media N/A
- Manipulation flags: OUT_OF_CONTEXT_QUOTE (a real quote stripped of the context that changes its meaning)

### C2: The town spent 4.2 million on the new bridge.

- Type: FACT; Verdict: **MOSTLY_TRUE**; Confidence: HIGH
- location: post, sentence 2
- Rationale: The audited budget shows 4.18 million, which rounds to the stated 4.2 million.
- Evidence (independent origins: 1):
  - [PRIMARY / SUPPORTS] Audited budget 2026 (`https://example.org/budget/2026-audit.pdf`) (accessed 2026-03-05): "Bridge construction: 4,180,000"
- Checks: numbers PASS (4.18 million rounds to 4.2); quote N/A; dates N/A; context PASS; media N/A

### C3: The bridge spending is up 300% from last year.

- Type: FACT; Verdict: **MISLEADING**; Confidence: MEDIUM
- location: post, sentence 2
- Rationale: Last year's line was a design-study budget of about 1.0 million before construction began; comparing it with the construction year says little about cost growth.
- Evidence (independent origins: 2):
  - [PRIMARY / CONTEXT] Audited budget 2026 (`https://example.org/budget/2026-audit.pdf`) (accessed 2026-03-05)
  - [SECONDARY / CONTEXT] Bridge budget explained (`https://example.net/news/bridge-budget-explained`) (accessed 2026-03-05)
- Checks: numbers PARTIAL (the arithmetic is right, the baseline is not comparable); context FAIL (different budget purposes); quote N/A; dates PASS; media N/A
- Manipulation flags: MISLEADING_STATISTIC (a number without its base, unit, period or comparison)

### C4: The attached photo shows the flooded main street yesterday.

- Type: FACT; Verdict: **FALSE**; Confidence: HIGH
- location: post image 1
- Rationale: The same image appears in an archived article from 2019. The post gives it a new date and event.
- Evidence (independent origins: 2):
  - [SECONDARY / REFUTES] Flood on Main Street (2019 archive) (`https://example.net/archive/2019/flood-main-street`) (accessed 2026-03-05)
  - [SECONDARY / REFUTES] Photo desk record, caption and date (`https://example.org/photo-desk/main-street-flood-2019`) (accessed 2026-03-05)
- Checks: media FAIL (earliest known appearance 2019-06-12); dates FAIL; quote N/A; numbers N/A; context FAIL (different event)
- Manipulation flags: RECYCLED_MEDIA (an old photo or video presented as new, or as from another event or place)
- Fact-checkers: Example Fact Desk (fictional) (`https://example.org/factcheck/main-street-photo`) rating "False", IFCN signatory: unknown
- AI-generation signals (evidence, not a verdict): no generative-model artefacts found; tool: example-detector (fictional); score: 0.12; note: inconclusive; the photo is old, not synthetic, so this does not bear on the verdict

### C5: This mayor is the worst Acme Town has ever had.

- Type: OPINION; Verdict: **NOT_A_CLAIM**; Confidence: HIGH
- location: post, sentence 4
- Rationale: An evaluative judgement, not a checkable fact.

### C6: The bridge will collapse within five years.

- Type: PREDICTION; Verdict: **NOT_A_CLAIM**; Confidence: HIGH
- location: post, sentence 5
- Rationale: A forecast. Its factual premise (the bridge's structural condition) would be a separate FACT claim; no inspection report was offered.

## Level parts

4 FACT/QUOTE claims checked; unreachable: 0; unchecked: 0.

| # | Verdict | weight | points | Manipulation flags |
|---|---|---|---|---|
| C1 | FALSE | 3 | 1000 | +0 |
| C2 | MOSTLY_TRUE | 1 | 100 | +0 |
| C3 | MISLEADING | 2 | 650 | +100 |
| C4 | FALSE | 2 | 1000 | +0 |

## Limitations

- Sample data: nothing here was checked against real sources.
- The IFCN status of the fictional fact-checker is marked unknown on purpose; real entries must be checked against the IFCN signatories list.

---
Generated by FNBF. Public sources only. Verdicts are the analyst's; read the evidence.
