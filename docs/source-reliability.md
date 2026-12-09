# Source reliability

Reliability belongs to a source *for a given claim*, not to a brand. Ask five questions and write the answers down.

1. **Proximity**: is it the original record (the document, the dataset, the recording, the person speaking) or a
   report of it?
2. **Independence**: does it have its own access to the facts, or does it repeat another source? Count origins.
3. **Expertise and accountability**: does the author have standing on this topic, and is there a correction policy
   and a named, reachable publisher?
4. **Incentives**: who benefits from this being believed (advertiser, party, state, seller)?
5. **Time**: was it published near the event, has it been updated, is it still current?

## Tiers (as used in `source_type`)

| Type | Examples | Use |
|---|---|---|
| PRIMARY | Legislation and court records, official statistics and registries, filings, full transcripts and recordings, original datasets, the study itself, the original publication, the speaker's own channel | Decisive. Prefer these. Check that you have the final version and that it was not later amended or retracted |
| SECONDARY | First-hand reporting by accountable newsrooms, expert analysis that cites primary records, official statements about events | Good for context and corroboration; follow its citations to the primary record |
| FACT_CHECK | Published fact checks (IFCN signatories first) | Evidence, not an oracle: read their sources, compare their claim wording with yours |
| TERTIARY | Encyclopaedias, summaries, aggregators | Pointers to primary sources only. Do not cite as proof |
| SOCIAL | Posts, comments, screenshots, forwarded messages | Proof of *what was posted*, never of what is true. Archive it; screenshots are easy to forge |

## Handle with care

- **Chatbots and AI summaries** are not sources. Open the page they cite; if you cannot find the passage, it does not support the claim.
- **Preprints** are not peer reviewed; **peer-reviewed** studies can still be weak, small, retracted or misquoted. Check the retraction status, the sample, the effect size and what the headline left out.
- **Statistics**: find the table, not the sentence about it. Record unit, base, period, geography, definition and revision date.
- **Press releases and wire copy** are one origin however many outlets print them.
- **State media and partisan outlets** can be primary for *what that body says*, and weak for everything else.
- **Archives**: a web-archive snapshot shows what a page said at a time. It does not prove the page was true.
- **Metadata** (EXIF, file dates, C2PA) can be stripped or forged. It is a lead; a missing manifest proves nothing.
- **Anonymous and new accounts** deserve no weight without corroboration, and no accusation either.

## Examples of public primary sources (check the current address before citing)

- Legislation: national gazettes and law databases (for Poland the ISAP database of the Sejm), EUR-Lex for EU law.
- Statistics: national statistics offices (for Poland the GUS), Eurostat, OECD, World Bank.
- Science: PubMed and Europe PMC, Crossref and OpenAlex for the record, ClinicalTrials.gov for trials.
- Fact-checkers: the IFCN signatories list (https://ifcncodeofprinciples.poynter.org/signatories), Google Fact Check Explorer
  (https://toolbox.google.com/factcheck/explorer), which aggregates `ClaimReview` markup (https://schema.org/ClaimReview).

Being on a list is not a verdict on quality. Confirm each organisation's IFCN status on the list before you write
`ifcn_signatory: yes`; write `unknown` when you did not.
