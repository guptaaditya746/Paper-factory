# Export: deviations from and additions to contract.md (Agent C, 7 Dec 2026)

Shapes the contract fixes are kept. Additions, all extra keys (nothing renamed or removed):

1. **Questions input** carries `spec` (not exported to `questions.jsonl`): effect `method` (entity id) and optional
   `margin`; trend `by` (setting name) and optional `margin`; list `of` (`subject` default, or `paper`);
   near_miss `near` (fact id); out_of_scope `name` (searched for in every paper). The contract does not say how
   phase 3 questions name these.
2. **Gold answers** add keys code needs or the scorer checks:
   effect `counts {improves, worsens, no_difference}` and `studies [{study, paper, method_fact, comparator_fact,
   comparator, delta, verdict}]` (the "study counts"); best `winner_fact`; trend `by`; list `of`; conflict values
   carry `fact`.
3. **Ids, not names**: `measure`, `dataset`, `about`, `winner`, `runner_up`, list `entities` are entity ids (paper ids
   for a list of papers). Names are in `world.json`.
4. **Numbers** are JSON numbers rounded half up to the fact's `decimals` (so 0.500 is written 0.5; the scorer
   reads the printed form from `facts.jsonl` + `decimals`). Effect `delta` = plain mean of the per-study deltas.
5. **Gold `papers`** for answerable questions = the papers the answer's facts are written in (from each fact's
   study); for not-reported questions = the question's papers.
6. **Where a result's dataset and subject live**: the result shape in the contract has no `dataset` field, so the
   export reads `fact.dataset`, else `about.dataset`; the subject is `about.method`, else `about.baseline`, else the
   one other `about` value. `not_reported` facts: `role: "not_reported"`, any `kind`, with `about`, `measure`,
   `dataset`. Measure direction: entity field `higher_is_better` (default true).
7. **Effect verdict rule** (contract names the values only): per study, `no_difference` when |delta| <= spec.margin,
   or, without a margin, <= the larger spread of the two facts. A tie between study verdicts stops the export.
8. **Extra files**: `data/dataset/webis/manifest.json` (`format: export-1`, counts, checks run, writer models,
   sha256 of every file). `facts.jsonl` rows are the world facts plus `paper` and `spans`
   (`[{paper, start, end, form: sentence|table|number, field?, table?, section, level?}]`).
9. **Schema validation**: paper and world files are checked by code for what the export uses (status, spans inside
   the text, numbers read back), not against A's JSON Schemas, which are not merged yet. Once
   `paperfactory.formats.validate` exists, call it in `build.export` first.
10. **pfbench**: the export refuses to write when `data/seed/webis/gold/` or `data/dataset/webis/questions/` (the old
    `evqa seed pfbench` output) exists. pfbench itself is not changed (not this agent's folder); running it on
    domain `webis` would still write those folders and must not be done.
11. **Not-reported search** covers sentences and Markdown table rows joined with their header row, and needs a
    decimal or a percent in the unit; a number written in words is not caught.
