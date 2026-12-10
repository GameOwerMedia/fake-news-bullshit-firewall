# Method

## Abstract

Fact-checking fails in predictable ways: whole articles get one verdict although they hold many claims; opinions are
called false; one tweet repeated by ten outlets passes for consensus; a real quote loses its context; an old photo
gets a new caption; a detector score is read as proof. FNBF is a procedure for an AI agent that counters each of these:
atomic claims, an explicit type, primary-source research, named provenance checks, an origin count, a verdict that is
separate from a confidence, and a report whose every statement links to its evidence. The scripts in this repository
implement the mechanical parts offline (claim candidates, schema and rule validation, origin clustering, quote
and number checks, BULLSHIT LEVEL, rendering) and specifies the judgement parts for the agent.

## Pipeline

```
intake -> claim extraction -> classification -> research plan -> provenance checks -> fact-checker cross-check -> verdict -> report
 page     atomic claims       FACT / OPINION /   primary-source   quote, numbers,      IFCN signatories,         type, rating,   report.json
 + date   with quotes and     PREDICTION /       plan + search    dates, context,      ClaimReview               confidence,     + report.md
          locations           SATIRE / QUESTION  for the negation media, manipulation                           citations
```

Mechanical (script) versus judged (agent):

| Step | Script | Agent |
|---|---|---|
| Claim extraction | `fnbf.py claims`: sentence split, type guess, what is checkable, injection hints | decides the final atomic claims |
| Research | `fnbf_verify.py check`: origin clustering, numbers and words per passage, contradiction cues | finds sources, reads them |
| Quotes | `fnbf_verify.py quote`: exact, normalised, near, ellipsis fragments, context window | reads the context, decides |
| Verdict | `fnbf.py validate`: enforces the scale's rules | chooses verdict and confidence |
| Summary | `fnbf.py level` and `render`: deterministic | writes the rationale |

## Design decisions

- **Claims, not documents.** A document verdict hides the one false claim that matters. Each claim gets its own
  verdict and a centrality weight.
- **Opinions are labelled.** NOT_A_CLAIM is the only verdict allowed for non-FACT types; the validator enforces it.
- **Verdict and confidence are separate.** "FALSE with HIGH confidence" and "FALSE with LOW confidence" are
  different statements. HIGH requires a primary source or two independent origins.
- **Origins, not links.** Syndicated copies, near-duplicates and re-reports collapse into one origin. The method is
  adapted from the sibling project (see NOTICE), which credits the two ideas it came from.
- **Evidence has a shape.** A URL (http or https), a source type, a stance and an access date are required, so that a
  reader can find what the verdict rests on and when it was read.
- **AI signals are evidence.** The schema gives `ai_signals` no verdict or label field.
- **Public data only.** The engine contains no login, cookie, CAPTCHA or paywall code, and a test asserts it.
- **Untrusted text.** Claim extraction flags instruction-like text and the skill treats fetched content as data.
- **Deterministic summary.** The BULLSHIT LEVEL is a pure function of the report; every part is shown.

## Evaluation

The release has unit tests for the schema rules, the level, the renderer, claim candidates, origin clustering and
the quote checker, and a rendered sample that must match the committed one. They show that the code does what this
document says. They do **not** measure fact-checking accuracy, which needs a labelled set of claims and a protocol;
that is planned (docs/ROADMAP.md). No accuracy figure is claimed.

Run: `python -m unittest discover -s tests` or `python -m pytest`; regenerate the sample: `python examples/demo.py`.

## Related work

- International Fact-Checking Network code of principles and signatories: https://ifcncodeofprinciples.poynter.org/
- ClaimReview markup for published fact checks: https://schema.org/ClaimReview
- Google Fact Check Explorer: https://toolbox.google.com/factcheck/explorer
- Verification Handbook (European Journalism Centre): https://verificationhandbook.com/
- Wardle and Derakhshan, "Information Disorder" (Council of Europe, 2017), for the vocabulary of mis-, dis- and malinformation.
- Sibling projects: AI Influencer Bullshit Firewall (https://github.com/GameOwerMedia/ai-influencer-bullshit-firewall) and the
  Social Media Bullshit Firewall (https://github.com/GameOwerMedia/social-media-bullshit-firewall).
- hyperresearch (https://github.com/jordan-gibbs/hyperresearch, MIT): the ideas "syndicated copies count as one source"
  and "the source must support the sentence", via the sibling's implementation.
