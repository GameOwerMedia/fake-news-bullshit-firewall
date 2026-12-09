# Two-judge cross-examination

FNBF does not call models. `scripts/fnbf_crossexam.py` gives the host agent the prompts and a JSON contract (`fnbf.judge/1`), and
merges two answers by fixed rules. Use two judges from **different model families** (see Judges below).

```
python scripts/fnbf.py crossexam contract                                   # the JSON contract
python scripts/fnbf.py crossexam judges                                          # configured judges, families, mode (exit 0 = two families, 3 = degraded)
python scripts/fnbf.py crossexam prompt report.json --judge A [--claims C1,C3]   # round 1 prompt (same packet for A and B)
python scripts/fnbf.py crossexam prompt report.json --judge B --other a.json      # optional round 2: B sees A's answer
python scripts/fnbf.py crossexam merge report.json a.json b.json [--out merged.json] [--allow-single-family]
```

The packet holds the FACT and QUOTE claims (opinions are not sent), their leads and any evidence so far, inside an untrusted-data
block. The judges read the sources themselves; FACT claims are judged on content, QUOTE claims on attribution and context only
(`attribution.status`: CONFIRMED, WRONG_SPEAKER, ALTERED, OUT_OF_CONTEXT, NOT_FOUND, UNCLEAR).

## Merge rules (no averaging)

| Case | Verdict | Confidence |
|---|---|---|
| same verdict | that verdict | the lower of the two; HIGH only if a PRIMARY source or two independent origins are cited, else MEDIUM |
| different decisive verdicts | MIXED | one step below the lower (never below LOW) |
| one side UNVERIFIABLE or UNREACHABLE, or no evidence cited | UNVERIFIABLE | one step below the lower |
| only one judge answered | stays UNCHECKED (`cross_exam_pending`) | LOW |
| same model family | refused; only with an explicit opt-in merged as "single-family check, lower confidence" (confidence one step lower, never HIGH, label in the report) | |

Disagreement sets `needs_human`. Manipulation flags are kept only when both judges raised them; the others are listed in
`cross_exam.contested_flags`. For QUOTE claims a differing attribution status becomes UNCLEAR. Each merged claim carries
`cross_exam`: the two judges (label, family, model, verdict, confidence), `agreement`, the rule applied and the judges' objections.

## Judges: any provider, one rule

FNBF calls no model, so it works with whatever the host agent can reach. Name the judges with `FNBF_JUDGE_A` and `FNBF_JUDGE_B`
(`family:model`, or only a model name) or in `$FNBF_HOME/judges.json` (`{"A": "anthropic:claude-opus-4", "B": "openai:gpt-5"}`); the
environment wins. The family is normalised from the vendor or the model name (anthropic: claude; openai: gpt, o1/o3/o4, codex; google:
gemini, gemma; xai: grok; meta: llama; mistral; alibaba: qwen; deepseek; zhipu: glm; moonshot: kimi; microsoft: phi; cohere: command;
amazon: nova; any other name stays as written), so "claude" and "Anthropic" are one family and cannot pass as two.

**Rule: judge B must be a different model family than judge A.** `crossexam judges` reports the mode:

| mode | meaning | what happens |
|---|---|---|
| `two_family` | A and B differ | normal cross-examination |
| `single_family` | A and B are one family | notice on stderr; `merge` refuses unless `--allow-single-family` / `FNBF_ALLOW_SINGLE_FAMILY=1` |
| `one_judge` / `unconfigured` | fewer than two judges named | notice; the judge answers may still name their family |

With the opt-in, the merged report carries `cross_exam_notice: "single-family check, lower confidence"`, each claim's `cross_exam` has
`mode: single_family` and the same notice, the markdown shows it in the header and at every claim, and confidence is one step lower
than the two-family rule would give (never HIGH). The schema accepts same-family judges only with that exact label. Hard facts and
primary sources still outrank both judges. MCP clients use the tools `crossexam_judges`, `crossexam_prompt` and `crossexam_merge`.
