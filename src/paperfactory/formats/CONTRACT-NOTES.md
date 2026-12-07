# Contract notes (Agent A, 7 Dec 2026)

Where the core engine's files differ from, or add to, `docs/design/paper-generation/contract.md`.

## Format names
- Base schemas keep paper-builder's names, now accepted in two spellings: `paperfactory.<name>/1` (what this code
  writes) and `paperbuilder.<name>/1` (old fixtures). Applies to world, plan, paper, draft, verdicts.
- New files use `<name>-1`: `table-1`, `settings-1`, `form-1` (form cards are B's files; `form.schema.json` here only
  validates them).

## World (`world.schema.json`)
- Result facts: `dataset` (entity id of the collection) and `setting` (dict) added as properties. The schema keeps
  them optional so paper-builder's caching fixtures stay valid; `ir.check_world` REQUIRES `dataset` on every result
  of an IR world (integration request, 7 Dec).
- `about` holds exactly one of `{"method": id}` or `{"baseline": id}`; the dataset is NOT in `about`.
  `result_about` of an IR world is `["method", "baseline"]`.
- One-value rule key: (about, dataset, measure, setting, **without**). `without` (the ablated component) is part of
  the key, so a full model and its ablation on the same setting are two values, not a conflict.
  Exception: facts listed together in a question whose `answer.op` is `conflict`.
- Not-reported facts: kind `absence` with `role: "not_reported"`, fields `{about, dataset, measure, setting?}`, no
  value (contract said "facts may carry role not_reported with {about, measure, dataset}" without a kind).
  `ir.check_world` rejects an absence that some result reports.
- Collection facts as in the contract, plus optional `decimals`; `value` may be a number or a string.
- Toy facts use `role: "background"` and `questions: []` (no questions exist yet).

## Plan (`plan.schema.json`)
- IR plans (those with `type`) also require `brief` (the paper's fixed idea, no numbers) and per section `title`,
  `kind` (form-card kinds plus `abstract`), `words`; optional `tables` (placed here), `discusses` (shown here,
  placed elsewhere), `task`. Optional top-level `pages`.
- Section `name` is a free id for IR plans (`abstract`, `s1_intro`, ...); paper-builder plans keep the fixed names.
- One paragraph per section, id = section name (the writer is section-level). Placements are sentence facts only;
  table facts come from the table specs.
- `references`: world paper ids (`P<n>`, must be in the paper's `cites`) or reference-pool ids.

## Table spec (`table.schema.json`)
- Fact cell `field`: `value`, `spread`, or `value_sd` (prints "value ± spread"); optional `mark` (e.g. "†").
- Label cells may hold numbers only if they are settings-sheet values (depths, runs, alpha).

## Settings sheet (`settings.schema.json`)
- As in the contract; `significance_test`, `alpha`, `encoder`, `first_stage`, `runs`, `hardware` may be null.
  `depths` means candidates re-ranked or retrieved per query (not a pool depth).

## Paper (`paper.schema.json`)
- `numbers[].placeholder` is the slot id (`R12`, `R12.sd`, `F3`), not `N-<k>`.
- `references[]`: `{number, ref, text}` plus `paper` when the reference is a world paper.
- New optional fields: `type`, `tables` (id, number, start, end), `checks` (check name -> problems), `calls` (one
  record per model call: step, section, model, served_model, prompt, prompt_sha256, input/output tokens, cached).
- `paragraphs` = one entry per section. Spans carry `section` and `paragraph` (both the section id), `level`
  `explicit` and `questions: []` until the plan step fills them. A table fact's span is its whole Markdown row.
- A failed paper has `text: ""` and no positions (paper-builder rule); the draft is written to `<P>.failed.md`.

## Packages
- `paperfactory/packs.py` became `paperfactory/packs/__init__.py`, so `paperfactory.packs.webis` imports.
- `pypdf` added to paper-factory's dependencies (for B's `webis_extract.py` and the realism counts).
