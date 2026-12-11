# Deep research and the answer gate

Two commands that sit on top of `check`: `research` finds and stores sources and exact passages, and `gate` checks a finished answer
against them. Standard library only. Output is JSON; exit codes: 0 ran, 1 ran with a refusal or with `--fail-on-unsupported`
findings, 2 bad input, 3 internal error.

The gate **reduces** unsupported sentences and says how many it removed or marked. It does not prove that the sources are right,
that the reasoning between them is sound, or that no contrary evidence exists. Nothing here promises an answer without
hallucinations.

## How it fits the pipeline

```
check            claims, a draft report.json (every FACT and QUOTE claim UNCHECKED)
research         from-report  -> one sub-question per central claim, written to a run folder
                 results / fetch / add-text / evidence   -> pages stored once, exact passages stored as evidence
                 attach       -> the run's evidence copied into the claims of the report (stance CONTEXT: you decide)
verdicts         the analyst sets verdict, confidence and writes the rationale, citing passages as [S1:e1]
gate check       the rationale of every claim that carries run evidence is checked against the stored pages
render           the report shows the gate header (counts per label) and the claims with UNSUPPORTED marks
```

`research` does not run beside `check`. `from-report` takes the claims, the claim types and the centrality `check` produced (the
same choice `evidence` makes: FACT and QUOTE, not context-only, most central first), and `attach` writes into the same `evidence`
entries of the same report, with the origin label that `independent_origins` and the BULLSHIT LEVEL already count.

### Which implementation won where both exist

| Question | Winner | Why |
|---|---|---|
| Is this quote in the source? | `fnbf_verify.quote_check`, unchanged | It judges a QUOTE claim and stays the check of `check` and of `fnbf_verify.py quote`. The gate's G4 asks something else: is the passage a sentence cites verbatim in the stored page. Both run. |
| Does the cited source support the sentence? | `fnbf_gate` G5 for sentences written with `[S#:e#]` | It compares numbers with units and rounding, dates, names, quoted strings and negation against the stored passage. `fnbf_verify.support` stays for `fnbf_verify.py check` on a loose list of URLs. |
| Are these sources independent? | The run's clusters for pages the engine fetched (near-duplicate text, canonical URL, publisher, wire markers) | They see the text. `fnbf_verify.independence` (URL and wire-marker clustering) stays for evidence that is only a URL. |
| Which fetcher? | `fnbf_netguard` through `fnbf_netfetch`, for everything | One address rule, one connection routine. The reference fetcher of the research core was looser (it allowed ports 8080 and 8443 and judged some mapped addresses by their embedded IPv4); the stricter guard rule now applies to `check`, `research` and `read` alike. |

## Commands

```
fnbf.py research init --run RUN --question "..." [--language en|pl] [--date-from D] [--date-to D]
fnbf.py research from-report report.json --run RUN         # sub-questions from the report's central claims
fnbf.py research plan --run RUN --plan plan.json            # or write your own sub-questions
fnbf.py research results --run RUN --query "..." --subq Q1 --results results.json   # results from YOUR search tool
fnbf.py research search --run RUN --query "..."             # only with FNBF_SEARXNG_URL set (your own SearXNG)
fnbf.py research fetch --run RUN --url URL | --query q1 [--limit 5] [--kind primary|secondary] [--ignore-robots]
fnbf.py research add-text --run RUN --url URL --text-file F [--title T] [--published D]   # text you got yourself
fnbf.py research read --run RUN --source S1 [--offset N] [--max-chars N]   # a slice inside a delimited data block
fnbf.py research evidence --run RUN --items items.json      # exact passages, checked verbatim at once
fnbf.py research gaps|stop|next-round|status --run RUN
fnbf.py research attach report.json --run RUN [--out-report OUT]
fnbf.py gate check --run RUN --report-json report.json [--strict] [--out-report OUT] [--verdicts V] [--fail-on-unsupported]
fnbf.py gate check --run RUN --report note.md [--strict]    # a note or an answer written with [S#:e#] ids
fnbf.py gate judge-pack --run RUN --report-json report.json  # the sentences and spans a judge reads (G8/G9)
```

### Search

The default is **search results the host agent brings itself**: the agent uses its own web-search tool and passes the list to
`research results`. FNBF never scrapes a commercial search result page. With `FNBF_SEARXNG_URL` set to the base URL of your own
SearXNG instance, `research search` queries that instance (it needs the `json` format enabled in its settings). That request goes through the
same address guard as every page fetch, with every redirect re-checked: an instance on a public address works, and one on a private
home-network address (192.168.x.x, 10.x.x.x, or a name that resolves there) is refused. The one opt-in is `FNBF_SEARXNG_ALLOW_LOCALHOST=1`,
which lets the request reach `localhost` or a loopback address (127.0.0.0/8, ::1) on your own machine, ignoring proxy variables; a redirect
from there is never followed to a non-public address. If your instance sits elsewhere in your home network, forward it to loopback (an SSH
tunnel does) or pass its results to `research results`. The keyed backends that already exist in
`evidence` stay as they are.

### One example, offline and reproducible

The data is fictional (`examples/research-demo/`). The page is supplied by hand, so nothing touches the network; with a network the
agent would run `research fetch --query q1` instead of `add-text`.

```bash
F="python skills/fake-news-bullshit-firewall/scripts/fnbf.py"; D=examples/research-demo; RUN=runs/demo
$F research from-report $D/report.json --run $RUN
$F research results --run $RUN --query "harbor bridge opening date" --subq Q1 --results $D/results.json
$F research add-text --run $RUN --url https://example.org/harbor-bridge --text-file $D/harbor-bridge.txt \
   --title "Harbor Bridge opens to traffic" --published 2026-12-02
$F research evidence --run $RUN --items $D/evidence.json
$F research attach $D/report.json --run $RUN --out-report $RUN/report.json
$F gate check --run $RUN --report-json $RUN/report.json --out-report $RUN/report.gated.json
$F render $RUN/report.gated.json --lang en
```

The rationale in the demo report says the bridge opened on 12 March 2024 and cost 900 million dollars, citing the page for both.
The gate keeps the first sentence (labelled `[single source]`, because one page is one origin) and marks the second: `[UNSUPPORTED G5:
number '900 million dollars' is not in the span]`. With `--strict` that sentence is removed instead, and the original text stays
in `rationale_ungated`. `render` prints the header with the counts per label. `tests/test_deep_wiring.py` runs this sequence.

## The gate

Per sentence, all deterministic (G1 to G7):

- **G1** split and classify (English and Polish). Questions, tagged opinions (`[opinion]`) and summaries (`[summary]`), and untagged
  sentences with no number, date, name or citation are NON-FACTUAL. Headings, list items, fenced code lines, image alt text, very short
  sentences ("Up 40%.", "Acme lied.") and lines worded like an abstention ("not found in the fetched sources") are checked like any
  other sentence as soon as they carry a number, a date, a name or a citation. A tag is ignored when the sentence has a number or a date
  (the result says so); a proper name alone does not override a tag.
  **Without `--strict-untagged`, a sentence with no citation, number, date, name or tag is not checked.** It keeps the label NON-FACTUAL,
  its result says `"checked": false` with the flag "not checked: no citation, number, date, name or tag", and the header counts it
  (`unchecked_untagged` in the JSON, "Not checked (no citation or tag): N." in the text; when N is above zero the header says how to turn
  the check on). "The company went bankrupt." and "The vaccine causes infertility." pass this way. Questions, tagged sentences,
  abstention lines and very short lines are also `checked: false` but are not counted: they are not claims. With `--strict-untagged`
  every untagged declarative sentence without a citation, a short one ("Prices fell.") too, is UNSUPPORTED at G2; tag opinions and summaries `[opinion]` or `[summary]`.
  Questions, tagged sentences and abstention lines keep their treatment. A sentence is a question only when its own last character, after the closing quotes
  and brackets that wrap it are taken off, is "?" and those wrappers open at the start of the sentence; `Smith said "why?"` is a claim about Smith. A sentence with a name,
  a number or a date is never exempt as a question. The same quotes and brackets are taken off before the words are counted.
- **G2** a factual sentence needs a `[S#:e#]` citation. **G3** the id must exist, the evidence item must belong to that source, and the
  stored text must still have its recorded hash. **G4** the cited passage must be in the stored page, verbatim after normalisation
  (a near match is accepted and marked `fuzzy`).
- **G5** the sentence's numbers (with units and rounding), dates, times, names, quoted strings and negation must be in the passage.
- **G6** independence: fewer than two independent origins among the supporting citations gives SINGLE-SOURCE. The origins are the ones
  `research gaps` counts: sources of one cluster, sources of one publisher, and a copy on another site of a page of that publisher are
  one origin (the clusters file itself keeps its narrower grouping). **G7** a span inside an injected
  instruction is UNSUPPORTED; a "currently" sentence gets the source date when the source is stale.
- **G8, G9** entailment, by judges. See below.

How the gate reads some inputs, so that its verdicts are not a surprise:

- **Dates.** `05.06.2024` (dots) is day first. With slashes or hyphens, Polish text reads day first and English text reads **month first**:
  `05/06/2024` is 6 May, and it is read as 5 June only when the first order is not a calendar date (`25/06/2024` is 25 June). One reading
  is kept, never both; if you mean 5 June, write `5 June 2024` or `05.06.2024`.
- **Numbers.** One reading per language: in English `.` is the decimal point and `,` groups thousands (`1.234` is 1.234, `1,234` is
  1234); in Polish the reverse. A figure that looks like a number but cannot be parsed (`1.234.56`) is an anchor that nothing can match.
  A number written with a number character (`½`, `²`, `⑩`, `Ⅳ`, as in `CO₂`, `m²`, `U²³⁸`) makes the sentence factual and is compared as one
  token, exactly as written and never folded to other digits: `10⁸` is not in a span that says `108`, `2` is not found inside `2024`, and
  `5 m²` is not `5 m2`. A token is the whole run of digits and number characters with their decimal and thousands separators, so the `10` of
  `10⁸`, `1½` or `10,857` is never a number of its own. Hidden characters (zero-width and other format characters, control characters other than
  whitespace, the combining grapheme joiner) are removed from the sentence and the span first, so `10<ZWSP>857` is `10857`.
  A sentence that carries such a token the span does not carry is UNSUPPORTED. Surrounding quotes and brackets are
  stripped before the length of a sentence is counted, so a short quoted or bracketed sentence is checked like any other.
  `K` after a number is kelvin, `‰` is per mille (not percent), `hundred` scales the number before it.
- **Names.** A prefix match of a name needs at least five shared letters and a length difference of at most two (`Mark` does not match
  `market`). Zero-width and other format characters inside a name are removed before matching, so `Ac<ZWSP>me` is `Acme`; bidirectional
  overrides and tag characters make the sentence UNSUPPORTED.
- **Negation.** A negation in the passage satisfies the sentence only when it negates the same words; a sentence's negation needs its own
  match, clauses are not cut at commas, and only the `no` of `no. 4` is exempt from the negation check.
- **`--strict`** removes UNSUPPORTED sentences only. SINGLE-SOURCE sentences stay in the text with their `[single source]` mark: a sentence that
  rests on one origin is flagged, not removed, and a sentence that changes the meaning of its passage without changing a number, name,
  date or negation ("released before" for "released on", an invented verb, swapped roles) is just as likely to stay. An independent
  verifier kept 8 of 12 such sentences in strict mode (reported to the author, not reproduced here). Without the two judges (G8, G9) the gate cannot see meaning.

Labels: SUPPORTED-BY-SPAN, SINGLE-SOURCE, UNSUPPORTED, NON-FACTUAL, CONTESTED. NON-FACTUAL does not mean "checked and found harmless": see
`unchecked_untagged` above. Only claims whose evidence came from the run (or whose
rationale cites run ids) are gated; the others are listed under `claims_not_gated` in the header and the render says so. A claim is
never reported as gated when it was not.

### G8 and G9 and the cross-exam

FNBF's own cross-examination (`crossexam`) judges whole claims, not sentences, so it is not called by the gate. The hook is the
verdict file: `gate judge-pack` lists the sentences that passed G1 to G7 with their spans, the host agent hands them to two judges
of different model families inside data blocks, and `gate check --verdicts file.json` takes `{"C1.s2": {"g8": "SUPPORTED", "g9": ["SUPPORTED", "PARTIAL"]}}`.
The header then records whether the judges named by `fnbf crossexam judges` were two families or one ("single-family check, lower
confidence"). Without verdicts the header says **entailment not checked**. When verdicts cover only some of the sentences that reached G8/G9, it says **partially checked by the supplied judges (G8/G9): N of M sentences checked, K not checked**; verdicts that match none of them, or a report in which no sentence reached G8/G9, are "entailment not checked" again, never "checked by the supplied judges".

## What the gate cannot catch

- A claim written as a plain statement with no citation, number, date, name or tag, unless `--strict-untagged` is on: such a sentence is
  not checked, and the header only counts it ("Not checked (no citation or tag)").
- A source that is itself wrong, satirical or fabricated but looks primary; evidence that was never fetched.
- Cherry-picking and one-sidedness: the gate sees only the sentences it is given.
- A true passage used for a wrong conclusion that keeps every number, name, date and negation of the passage: a swapped verb, an
  invented cause, swapped roles, a swapped ordinary noun next to the same date. Four of the five such rows in the fixture set pass as
  supported; only a judge at G8 or G9 can see them, and judges disagree with people on a real share of cases.
- Numbers in words beyond twenty, relative dates, currency conversion, unknown unit pairs, and any language other than English and Polish.
- Injection text it has no pattern for. The scanner is a list of phrasings, not a guarantee; that is why fetched text is shown only
  inside data blocks and the agent is told to treat it as data.
- `add-text` text proves only that the passage is in what the agent stored, not that it came from the URL (`origin: agent-supplied`).
- A loose paraphrase that carries every anchor: the thresholds were set on a small fixture set, not on real reports.
- The opposite error, a false alarm: a correct sentence is marked UNSUPPORTED (G5) when its cited span does not contain the name the sentence
  uses. "The Eiffel Tower is 330 metres tall" fails against a span that says "The tower is 330 metres tall" (`name 'Eiffel' is not in the span`).
  The fix is on the agent's side: cite a span that carries the full name, or word the sentence like the span.

## Measured catch rate

From `python tests/catch_rate.py` on this repository (29 fictional pages, 91 hand-written sentences, 44 generated mutants).
**The fixtures, the gate and the mutants share an author, so these numbers are an upper bound, not a promise.**

| Set | Rows | Removed or marked | Single-source | Passed |
|---|---|---|---|---|
| Rows with the expected label and failing gate | 91 | 91 as expected | | |
| Good sentences kept as SUPPORTED-BY-SPAN | 24 | 24 kept, 0 false alarms | | |
| False, unsupported and known-limit sentences (hand-written) | 55 | 49 (89%) | 2 | 4 (the known limits) |
| of which the original rows | 39 | 34 (87%) | 1 | 4 |
| of which the rows added later (16 cases the first set did not contain) | 16 | 15 | 1 (the ambiguous slash date, by design) | 0 |
| Sentences resting on one origin (syndicated, one publisher, one page) | 7 | 0 | 7 | 0 (flagged, which is the right answer) |
| Generated mutants of supported sentences (number, date, entity, negation, unit) | 44 | 43 (98%) | 1 | 0 |

The first set of 39 rows was written before holes were found in the gate (a claim in a heading, after an unclosed code
fence, inside abstention wording or behind a two-word sentence; a name matched by its first letters; a negation found anywhere in the
passage; per mille read as percent; `1.234` read as 1234; a year read as a quantity; an unparseable number dropped; `300 K` read as
300000; a claim in image alt text; both orders of a slash date). It contained none of them, so its 87% did not show them. The 16 added
rows are those cases. Run against the code before the fixes, the same 16 rows were removed or marked in **none** of the cases (9 stayed
as single-source, 7 passed as non-factual or supported); with the fixes 15 are removed or marked and one stays by design:
`05/06/2024` is read month first in English, so a passage that says 6 May supports it.

## What leaves the machine

| Command | Sent, to whom |
|---|---|
| `research init`, `plan`, `results`, `add-text`, `read`, `evidence`, `gaps`, `stop`, `next-round`, `status`, `from-report`, `attach`, `gate` | Nothing. Local files in the run folder. |
| `research fetch` | One GET per URL to that page's host, with the FNBF user agent and no cookies. Redirects are walked one hop at a time: before a hop is requested its target passes the address guard and the robots.txt of its own scheme and host, and a refused target is never requested; every hop counts as one fetch of the budget. The robots.txt request and every hop of one page share one 60 s deadline. robots.txt of the host is read first (one request per host and run) with the rules of `check`: 2xx applies the rules for the token `FNBF`, else `*`; 4xx means no rules; a 3xx answer is never followed (it means the same as a 5xx answer), a 5xx answer, another status or a network error means the page is not fetched, and the result says `ROBOTS_UNCHECKED: could not check robots.txt, assumed disallowed` (not "the site disallows"); a refusal by the address guard refuses the fetch. `--ignore-robots` opts out for one call (command line only, not over MCP). |
| `research search` | Your query, to the SearXNG instance you named in `FNBF_SEARXNG_URL`, and nothing else. |

The run folder lives under `FNBF_HOME` (or the folder you pass) and holds the fetched pages. Delete it when you are done.

## MCP

`fnbf mcp` exposes `research_init`, `research_plan`, `research_results`, `research_fetch`, `research_read`, `research_evidence`,
`research_gaps`, `research_status`, `research_next_round`, `gate_check` and `read_public`. They write nothing outside the server's own
run folders and send nothing except the guarded fetches named below. It does **not** expose the account check or the third-party reader
flag, and no tool takes a file or folder path or the name of a program to run. What each tool takes:

- `research_init`: the question and a language; it returns a run id. Every other research tool and `gate_check` take that `run` id, which the
  server hands out; a run lives under `FNBF_HOME/runs`, and an id that is not one of them is refused.
- `research_plan` (a plan object), `research_results` (a query and search results the agent already has), `research_evidence` (evidence items),
  `research_read` (a source id and a window), `research_gaps`, `research_status`, `research_next_round`: data only.
- `research_fetch`: URLs or a query; each URL is fetched through the address guard.
- `gate_check`: a `run` id and the report text, and optionally `strict` (remove the unsupported sentences), `lang` and `strict_untagged`
  (boolean, default false: require a citation or a tag on every declarative sentence, as `--strict-untagged` does). Its answer carries
  `unchecked_untagged` in the header.
- `read_public`: a reader name from a fixed list and up to six strings (URLs, ids or account names, as that reader expects); the only options passed
  through are `--captions`, `--archive-fallback` and `--lang xx`; any other option is refused.
- `extract_claims`, `validate_report`, `render_report`, `crossexam_judges`, `crossexam_prompt`, `crossexam_merge`: text, report objects and judge
  answers; they fetch nothing and read no file the caller names (the three `crossexam_*` tools read the judge settings from the environment or from
  `FNBF_HOME`, which the caller cannot change).
