# Manipulation patterns

Codes used in the `manipulation` field of a claim. Each flag is a finding with a check; tag it only after you did the
check. Examples are fictional.

| Code | What it is | How to check |
|---|---|---|
| OUT_OF_CONTEXT_QUOTE | A real quote stripped of the context that changes its meaning | Find the full original; read the sentences around it and the question asked (`fnbf_verify.py quote` shows the context window) |
| FABRICATED_QUOTE | A quote nobody can be shown to have said | Search the full transcript, recording and the person's own channels; absence from one source proves nothing, absence from all primary records is a strong sign |
| FALSE_ATTRIBUTION | A real statement credited to the wrong person, place or organisation | Trace the statement to its first appearance and author |
| RECYCLED_MEDIA | An old photo or video presented as new, or as from another event or place | Reverse image or video search, earliest appearance, archive snapshots, landmarks and weather |
| EDITED_MEDIA | Cropped, spliced, retimed, captioned or otherwise altered media | Find the unedited original; compare frame by frame; check the audio track and the cut points |
| CHERRY_PICKED_DATA | A true figure chosen to hide the rest of the data | Open the full table; check neighbouring periods, regions and series |
| MISLEADING_STATISTIC | A number without its base, unit, period or comparison | Find the table; recompute; compare like with like (absolute versus relative, per capita) |
| FALSE_DATE | Wrong or invented date or order of events | Primary records with timestamps; archives; the original publication date |
| FALSE_LOCATION | Wrong or invented place | Landmarks, signage, language, shadows, geolocation from the original file |
| FALSE_CAUSALITY | Correlation or timing presented as cause | Look for confounders, the study design and what the authors themselves claim |
| MISSING_CONTEXT | Technically true, but the missing context reverses the impression | State the context and what it changes |
| IMPOSTOR_SOURCE | A fake or look-alike outlet, account or document | Check the domain, the account's history and verification, and the original publisher's own site |
| SATIRE_AS_NEWS | Satire or parody presented, or taken, as news | Check the outlet's about page and the first appearance |
| HEADLINE_MISMATCH | The headline claims more than the body supports | Compare the headline's claim with the body and with the primary source |
| SELECTIVE_OMISSION | Relevant facts left out of an otherwise accurate account | List what a complete account would include and whether the sources had it |
| SYNTHETIC_MEDIA | Media made or substantially changed by AI and shown as a real recording of a real event | Find the real event's own record (the outlet, the agency, the person's channel), the earliest copy and any content credentials; a signal from a detector is only a lead. Set after verification, and `validate` accepts it only when the same claim has an evidence entry with stance REFUTES and a non-empty excerpt (a PRIMARY source that only supports the item or gives context does not count) |
| FAKE_SCREENSHOT | A screenshot of a post, message or page that never existed in that form | Look for the original at the claimed address and in archives, compare the layout and the date format with the platform of the claimed day, and ask the named account or outlet (`fnbf.py screenshot` lists hints for this; they are never a finding). Set after verification; same evidence rule as SYNTHETIC_MEDIA |

## A worked pair (fictional)

Post: "Mayor Roe said: we will close every school in the district by 2027."
Transcript: "Rumours say we will close every school in the district by 2027. That is false."
The words exist; the claim made ("the mayor said the town will close the schools") is FALSE. Flag:
OUT_OF_CONTEXT_QUOTE. Check results: quote FAIL, context FAIL. This is exactly the case `examples/sample-report.json` records.

Both new codes are the analyst's decision after the check. A tool result (an `ai_signals` entry, a screenshot hint, a content-credential
line) is a lead and never sets them.

## Not a manipulation pattern

Style, tone, bias or anger do not by themselves make a claim manipulative. Label opinions as opinions. A flag needs
a mechanism (what was changed, cut, moved or left out) and evidence of it.
