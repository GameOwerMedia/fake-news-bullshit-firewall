# Evidence layer (Phase 2, text only)

`fnbf.py evidence report.json` (or `fnbf.py check <url> --evidence`) asks search providers about the most central FACT and QUOTE
claims (default 8, `--max-claims`) and stores what they return as **leads** in `claim.leads`, with a `claim.lead_summary`. Code:
`scripts/fnbf_evidence.py`. Tests are offline (fake network); the network is used only when you run the command.

**A lead is not evidence.** It is a search hit. Read it; if it holds up, move it into `claim.evidence` with a stance and the date you
read it. Leads never change a verdict, and a ClaimReview hit may be about a similar, not the same, claim.

## Providers

| Provider | What it finds | Source type | Key | When it runs |
|---|---|---|---|---|
| google_factcheck | Google Fact Check Tools API, published ClaimReview fact checks | FACT_CHECK | `FNBF_GOOGLE_FACTCHECK_KEY` | every claim, when the key is set |
| openalex | OpenAlex works (scholarly) | PRIMARY | none (polite pool: `FNBF_CONTACT_EMAIL`) | claims that mention a study, research, a journal |
| crossref | Crossref works with DOIs | PRIMARY | none (polite pool: `FNBF_CONTACT_EMAIL`) | as openalex |
| wikipedia | Wikipedia page search (en or pl, from the report language) | TERTIARY | none | every claim (background, never the deciding source) |
| wikidata | Wikidata entities: who is the speaker or the named entity | TERTIARY | none | claims with a speaker or a named entity; for a QUOTE whose speaker kind is unknown, a public-role description makes the speaker public, no entity makes the quote context only |
| eurostat | Eurostat statistics API: latest value of unemployment (une_rt_m), HICP inflation (prc_hicp_minr, ECOICOP 2; prc_hicp_manr stopped at 2025-12), population (demo_pjan) for the EU or a named country | PRIMARY | none | claims with a number and one of those topics |
| isap | Polish Journal of Laws (Dz.U.) via the Sejm ELI API, acts of the year the claim names, matched by title words | PRIMARY | none | claims that name a law (ustawa, rozporządzenie, kodeks) and a year |
| gdelt | GDELT DOC 2.0 news article search | SECONDARY | none | every claim; at most one call every 10 seconds; after HTTP 429 one wait (Retry-After, else 30 s) and one retry, then off |

Environment variables (names only, values never enter the repo or the reports):
- `FNBF_GOOGLE_FACTCHECK_KEY`: an API key for the Fact Check Tools API (Google Cloud). Without it the provider is "not configured".
- `FNBF_PROVIDERS`: comma list to run only some providers, for example `wikipedia,gdelt`.
- `FNBF_CONTACT_EMAIL`: contact address sent to OpenAlex and Crossref (their polite pools); optional, unset by default, and then requests carry no `mailto` parameter.

Statuses in `report.evidence_run.providers`: `ok`, `not configured (VAR)`, `disabled (FNBF_PROVIDERS)`, `stopped: HTTP 429 (rate limited)`.
Per-claim errors (unreachable, HTTP errors, an answer that is not JSON) are in `lead_summary.errors`; the run goes on.

Notes from testing (2026-12-09): the ISAP keyword search endpoint (`/eli/acts/search`) answered "Request Rejected", so the provider reads
the per-year list of acts and matches titles locally; GDELT rate-limits strictly (HTTP 429), which stops the provider for the run.
Nothing is retried around a refusal.

## What happens to the hits

1. **Deduplicated** by canonical URL (tracking parameters, `www.`, `amp` removed; fnbf_verify.canonical).
2. **Primary first**: PRIMARY, then FACT_CHECK, SECONDARY, TERTIARY; at most 8 leads per claim.
3. **Clustered by origin** with fnbf_verify.independence (same publisher, same wire copy, near-duplicate text, one linking to the
   other): each lead gets `origin`, and `lead_summary.origins` counts independent origins, not links.
4. **ClaimReview** hits get `ifcn_signatory` (`yes`, `no`, `unknown`) from the IFCN snapshot below.

Queries: a QUOTE claim is searched by speaker and the first words of the quotation (GDELT: as an exact phrase); a FACT claim by its
named entities, numbers and key words. The claim text is sent to the provider; a check of private material should use `--text`
without `--evidence`.

## IFCN signatories snapshot

`data/ifcn-signatories.json` is a dated copy of the public IFCN Code of Principles signatories list (`source_url`, `api_url`,
`retrieved`). It keeps organisation fields only (name, profile slug, website domain, status, approval date, expired), no people.
`fnbf.py ifcn info` shows its date, `fnbf.py ifcn lookup <domain>` checks one domain offline, `fnbf.py ifcn refresh` rebuilds it from
the list the public signatories page loads (a read without login; the old file is kept when fewer than 20 entries parse). "Verified
Signatory" and "In Renewal" count as `yes`, "Expired Signatory" as `no`; a domain that is not listed is `no` as of the snapshot date.
