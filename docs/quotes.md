# Quotes: finding the first record

A QUOTE claim says that a person or an organisation said certain words. It is judged on **attribution and context**, not on whether
what was said is true (docs/verdict-scale.md): did this speaker say these words, in this sense, when and where the claim says?
The words of a private person (a witness, a relative, a resident) are context only and are never searched or judged.

`fnbf.py quote find` builds the research plan for one such claim. It is offline and read-only: it searches nothing, fetches nothing and
opens nothing. The queries are for your own search tool; the links are for a human to open.

```
python skills/fake-news-bullshit-firewall/scripts/fnbf.py quote find "<words>" --speaker "<public figure or organisation>" \
    [--claimed-source URL] [--claimed-date YYYY[-MM[-DD]]] [--json]
```

MCP: the tool `find_quote(words, speaker, claimed_source?, claimed_date?)` returns the same plan as JSON (`fnbf.quote-plan/1`).

## What the plan holds

1. **The words, normalised.** Quote styles, dashes and spacing unified (the same normalisation `fnbf_verify.py quote` compares with); the
   `loose` form also drops case, accents and punctuation, and the fingerprint (`sha256:` and 16 hex digits of the loose form) is the same for
   the same words written in another style. A quotation of more than 20 words is also searched by its first and last ten words,
   because search engines cut long phrases.
2. **The search order**, first record first, because a quote is only as good as its oldest reliable copy:
   1. the speaker's own channel and the **full recording or transcript** of the event the words are said to come from (a clip, a post or an
      article is not that record);
   2. archives and books: the Internet Archive (full text), book search, and the captures of the page that carries the quote now
      (when `--claimed-source` is given);
   3. parliamentary and court records, official gazettes and press archives (PRIMARY sources that date their entries);
   4. only then the fact-checkers (IFCN signatories): a rating is a lead to their sources, not evidence by itself.
3. **Queries**: the exact phrase, the phrase with the speaker, the phrase before the claimed date (`before:` when `--claimed-date` is given),
   and the **negation queries**: a denial by the speaker ("never said"), corrections and fact-checks ("did not say", misattributed, fake
   quote), and the full sentence ("misquoted", "out of context").
4. **The comparison step**: `fnbf_verify.py quote --quote "<the words>" --source-file FILE` against the text of each source you found, word
   for word: EXACT, NORMALIZED, NEAR, PARTIAL or NOT_FOUND, with the context window to read. Run it on the first record, then on the source of the claim.
5. **A suggested attribution status**, only as a suggestion: CONFIRMED, OUT_OF_CONTEXT, ALTERED, WRONG_SPEAKER, NOT_FOUND or UNCLEAR, with what
   each one needs. The analyst decides the status and the verdict. Absence from one source proves nothing; `FABRICATED_QUOTE` needs the whole search.

## Dates

If the first record is **later** than the claimed date, the date is wrong (`FALSE_DATE`). If it gives another speaker, the attribution is wrong
(`FALSE_ATTRIBUTION`, `WRONG_SPEAKER`). If the words are there but the sentences around them change the sense, it is `OUT_OF_CONTEXT_QUOTE`.

## Limits

- Nothing is searched for you, so the plan finds nothing by itself.
- A speaker the engine cannot place (a full name without a title) is marked `unknown`; if that person turns out to be private, the words stay context only.
- The database of known misattributed quotes is planned (docs/ROADMAP.md) and is not used.
