# kgbench internal contract, version 4 (9 Dec 2026, simplification)

Five stages: **1 world, 2 papers, 3 integrity, 4 questions and gold, 5 validation (+ audit gate)**. Plan stage, promise
kinds, the study repair loop and the ledger-first question path no longer exist (see `reviews/simplification_plan.md`,
results in `reports/final/simplification_results.md`). Package `paperfactory.kgbench` (in `services/paper-factory/src/`);
tests in `src/paperfactory/tests/kgbench/`; run `cd services/paper-factory && uv run pytest -q src/paperfactory/tests/kgbench`.

## 0. Principles

- **Haiku only.** All LLM calls go through `llm.ask_json`, `llm.ask_items` or `llm.ask_text`; `Config` refuses non-Haiku models.
- **Python checks, Haiku interprets.** Python does ids, schemas, arithmetic (`derived`), tables, offsets, hashes, set logic,
  routing, what counts as resolved and every structural check. Haiku writes the world, papers, questions and gold and
  judges meaning. Python checks are authoritative; the reviewers are noisy, so every issue they report is recorded with
  whether the one repair resolved it (`world_review.json`, `integrity.json`).
- **One review, one repair, then stop.** Each of stages 1 and 3 has one complete-context review and one focused repair.
  There is no second reviewer and no repair loop. A material issue the repair did not resolve stops the run with a failure
  manifest (`failed_stage`, `failure_details.json`, the issue records).
- **One content policy** (`prompts/_policy.md`): the world controls *material scientific commitments* (findings, results,
  values, definitions, hypotheses, method choices, limitations, contributions, conclusions, claims about cited papers).
  Explanations, examples, methodological clarification, background, accurate descriptions of cited work and supported
  synthesis are never defects.
- **No shape is mandatory.** No fixed counts, roles, hypotheses, limitations, experiments, numbers or citation errors.
  A paper's required contributions come from the idea as free text (`promised`) with `delivered_by` ids.
- **Qualitative knowledge is first class.** A proposition needs no design, measurement or number.
- **Nothing is silently cut.** No `[:N]` on scientific content in a prompt. Big task: split it.
- **Prompts** follow `docs/prompt-writing.md`; examples come from unrelated fields. A prompt change copies the old file to
  `prompts/vN/` (current: `v12/`) and needs a practice run before any test run. Old folders are never loaded.
- **Effort.** Generation and writing use the default; verification, review and comparison use `effort="low"` (gold: medium).
- **Stage cache.** `llm.cached(cfg, name, inputs, make, prompts=[...])`: key = the stage's prompt versions, model, ontology
  and every input. Resume = run again into the same folder. The manifest also records a hash of all kgbench sources and prompts.
- **Cost control.** `Config.retries_by_stage`, `Config.budgets` (new tokens per stage prefix) and `Config.total_budget`
  (exceeded = `StageError`; CLI default 2,000,000). The total budget caps the whole collection: a run into a folder that
  already has `private/calls.jsonl` starts its counter at the tokens recorded there (`llm.recorded_tokens`), so a resume
  cannot exceed the cap. Usage separates replayed calls from new calls.
- **Support is judged by Haiku.** Python checks that evidence exists, offsets and quotes are exact and set logic holds;
  whether a passage supports a statement is Haiku's judgement (check_paper_integrity, judge_gold).

## 1. Vocabulary: the single definition is `ontology/ontology.ttl`

`study.py` loads the names below from the ontology file at import time. Python constants must not repeat them by hand. The prompts list them, and a test checks that each prompt's list equals the ontology.

| Group | Values |
|---|---|
| Proposition types (subclasses of `sci:Proposition`) | ResearchQuestion, ResearchObjective, Motivation, Definition, Distinction, Method, Assumption, Hypothesis, Observation, Result, Interpretation, Contribution, Limitation, AttributedClaim |
| Statuses (`sci:Status` instances) | `established` (shown by this paper's own evidence or analysis), `proposed` (put forward by the paper: a definition, framework, method or category scheme; nothing to test), `hypothesised` (a candidate explanation or prediction, not yet shown), `inferred` (a conclusion the paper draws from its evidence, going somewhat beyond it), `open` (explicitly unresolved), `refuted` (shown false by this paper), `inconclusive` (examined, but the evidence does not decide) |
| Proposition relations (`sci:` properties between propositions) | supports, contradicts, qualifies, refines, extends, derivesFrom, motivates, tests, answers, replicates, failsToReplicate, competesWith |
| Paper links (`sci:PaperLinkKind` instances, between papers) | extends, refines, replicates, applies, compares, validates, develops, synthesises, disputes, critiques |
| Fidelity of an AttributedClaim | accurate, overstated, inaccurate |

A paper link always means "the `from` paper cites the `to` paper". The `to` paper is earlier, meaning it comes earlier in the papers list, and its year is less than or equal to the citing paper's year.

## 2. The world (stage 1, `study.py`; stored as `private/study.json`, export `study.ttl`)

One canonical JSON representation. Calls: `generate_world` (idea, options, N_PAPERS in; world out), `review_world`
(the complete world, effort low), `repair_world` (the world and ALL issues in; ops out). `study.build_world` runs them:

```
{"id", "papers": [{"id","title","year","role","contribution","method","cites",
                    "promised": [{"id":"PaperA.C1","what": free text,"delivered_by": [ids of this paper's propositions or designs]}]}],
  "links": [{"from","to","kind","note"}], "entities", "designs", "propositions", "measurements", "derived"}
```
The world holds objectives and research questions, contributions, methods and designs, findings, definitions, distinctions,
interpretations, limitations, cross-paper relations (links, AttributedClaims with fidelity, proposition relations) and
measurements only where a design has them. Python adds `cites`, promised ids and `derived` (baseline differences), fills
omitted optional keys, and tolerates `{"kind","to"}` for `{"rel","target"}` relations.

`validate_study(study, n_papers)` (Python issues, all material): id formats and uniqueness, vocabulary, references, paper
order and links (connected, cited paper earlier), attribution rules (every link has an AttributedClaim; `about` belongs to
the cited paper), `derived` equals the recomputation, `promised` items delivered by existing items of the paper, no internal
ids in printed text, 1 to 40 propositions per paper (a technical cap). A study without `promised` (older fixtures) is not
checked for it.

Flow: `generate_world` is checked by `validate_study` inside the call (bounded retries with the complete previous reply);
`review_world` reports issues of kinds `conflict_unexplained`, `status_unsupported`, `measurement_mismatch`,
`attribution_mismatch`, `promise_undelivered` (all material); if there are issues, ONE `repair_world` returns ops
(`upsert`, `remove`, `set_contribution`, `set_promised`; `apply_ops` is pure) and the repaired world must pass
`validate_study`. Python decides *resolved*: an issue is resolved when the repair changed (added, removed, edited) an item
it names (`changed_ids`). Any unresolved issue raises `StageError("world")`. Everything is in `private/world_review.json`
(`issues` with `resolved`/`changed`, `ops`, `unresolved`); the draft is `world_draft.json`.

## 4. Briefs and papers (`papers.py`; stage 2, the writer is unchanged)

**Briefs are built by Python, with no LLM call.** `build_brief(study, pid, options) -> dict` holds connected knowledge:
```
{"paper": {"id","title","year","role","contribution","method"},
 "knowledge": [{"id","type","status","statement","scope","design",
                "relations":[{"rel","target","target_statement","target_paper"}]}],   # this paper's own, non-attributed propositions
 "designs": [{"id","kind","description","entities":[{"name","kind","description"}],"tables":["T1"]}],
 "entities": [{"name","kind","description"}],               # every entity this paper's designs or measurements use
 "tables": [{"id":"T1","design":"X1","measure":name,"caption":str,"markdown":str}],
 "cites": [{"paper","title","year","link_kind","note",      # outgoing links of this paper
            "claims":[{"id","attributed":statement,"original":about statement,"fidelity",
                       "instruction": str}]}],              # e.g. "state this accurately" / "state it as written: it overstates the cited finding (intentional)"
 "open_points": [ids of own propositions with status open, inconclusive or hypothesised, or with a competesWith/contradicts relation],
 "limitations": [ids of own Limitation propositions and of propositions that qualify own propositions],
 "options": {...}}
```
- **Tables.**
  - One table per (design, measure) with measurements. Rows are subject (+ condition); columns are contexts, or a single value column if there are none.
  - With a baseline, add a "Δ vs <baseline subject name>" column whose values are exactly the derived values (row − baseline).
  - The caption names the measure entity and the design.
  - Numbers have 3 decimals; text values are printed as they are.
- **Writing (prompt `write_paper`).**
  - The writer gets: its brief, and for each cited paper the published text of that paper's propositions that its claims are `about`. Cited papers are written earlier, so this is their final published wording: the section around the quote. The writer never sees the whole collection.
  - Placeholders are `[[TABLE T1]]`; Python substitutes them.
  - The writer chooses sections that fit the paper's method. Required are only: the title line, Abstract, Introduction, a concluding section, References and the synthetic notice line (Python appends it).
- `check_paper(md, brief, study) -> list[str]`:
  - required parts present;
  - every table placeholder used once;
  - no private ids, meaning the actual ids of this study (paper, entity, design, proposition, measurement, derived ids), matched case-sensitively at word boundaries;
  - every number in the prose comes from the allowed set: measurement values, derived values (with rounding to 1–3 decimals and percent forms), numbers that appear in this study's statements or descriptions, years, integers ≤ 20, section and table numbering;
  - no DOIs or URLs;
  - at least 1200 words.
- **Passages** (`papers.passages(md)`): every sentence of a text block (captions included) and every data row of a
  table gets an id P001…, with offsets; title, headings, notice and references get none. Ids hold for one document
  version (`doc_version` = sha256 prefix) and are recomputed after any change. `numbered(md, focus)` is what a
  checker sees; with `focus` only the passages of those blocks carry ids.
- **Local repair** (`papers.repair_blocks`, prompt `repair_passages`): Haiku gets only the target blocks
  (paragraphs) with their problems, the neighbouring paragraphs (read-only), the controlled commitments involved
  and the policy, and returns replacement paragraphs. Python splices them (`splice` maps unchanged spans to the
  new document), keeps an edit only if it is prose and adds no `check_paper` failure, and rejects the others.
- **Reuse.** `generate_papers(..., previous)` reuses an earlier paper with no call when its brief is unchanged, or
  differs only in table labels (`presentation_only`: same knowledge, cites and cell values; Python re-renders the
  tables), when every cited paper was reused and the paper passes `check_paper`.

## 5. Integrity (stage 3, `integrity.py`)

Per paper, oldest cited paper first (independent papers in parallel): **Python first** (`papers.check_paper`: ids, tables,
numbers from the allowed set, DOIs, length, `check_citations` for titles, years and chronology), then ONE
`check_paper_integrity` call (effort low; input: the numbered paper, the world's statements, designs and promised
contributions for this paper, and what it says about cited papers with the cited paper's own wording). Issue kinds:
`contradiction`, `invented_finding`, `unsupported_conclusion`, `missing_contribution`, `invalid_scope`, `wrong_attribution`,
`numeric_inconsistency`. Each issue names passage ids (Python checks they exist), a `missing_contribution` names the promised
id. Explanations, examples, background, accurate descriptions of cited work and supported synthesis are not defects.

If issues were found: ONE local repair of the flagged paragraphs (`papers.repair_blocks`, prompt `repair_passages`; Python
splices, keeps an edit only if it adds no `check_paper` failure), then ONE recheck call restricted to the changed paragraphs.
An issue is resolved when its paragraphs changed and the recheck does not report the same kind again. Any unresolved
issue, any new issue of the recheck, or any `check_paper` failure left stops the run (`StageError("integrity")`).
`private/integrity.json` records every issue, the repair (targets, changed blocks, rejected edits), the recheck issues and
the remaining ones.

## 5b. Questions and gold (stage 4: `generate._question_first`, `benchmark.*_qf`)

The only question path. Questions and gold come from the published papers (checked by stage 3), not from a ledger of
planned occurrences; the world's statements are hints for question writing, never evidence.

1. **Candidates** (`questions_from_papers`, one call). Inputs: the published papers, the planned points of the world
   (`study_points`: hints, never evidence), the links and the options (`opportunities` is always empty: there is no plan). Output:
   `{"category","question","targets":[point ids "PaperX:K03"]}`. Python drops a candidate with a private id (the ids of
   this run only), unknown targets, a wrong citation_fidelity target count or a near-duplicate; a vague referent
   (`vague_referents`) is not a rejection but forces a rewrite in the gold call.
2. **Gold** (`gold_from_passages`, batched). Inputs: the papers with a passage id on every sentence and table row, the
   questions. Output per question: `answerable`, `reference_answer`, `verdict`, `required_propositions`,
   `essential_qualifications`, `optional_context` (each with `evidence_sets` of `PaperX:P012`; inner list = AND, outer
   list = OR), `unjustified_conclusions` and `question_review` (eight booleans, issues, `revised_question`).
   A qualification is essential only when leaving it out makes the answer misleading or fails the question; other
   caveats and other acceptable answers go to `optional_context`. A citation_fidelity verdict follows the passages and
   may be `insufficient_support` or `contradicted`; nothing is planted.
3. **Python builds the evidence records** (`qf_ledger`, `add_refs`): exact span, quote, section and document hash of
   each cited passage. Python checks every reference exists, the set logic, and for citation_fidelity that every
   inner list holds passages of the citing and the cited paper. A question the review rewrote gets new gold
   (`regold_revised`); a rewrite or a question that copies its gold (`rewrite_leak`, `question_leak`) is rewritten once
   or dropped. Limit (E16): the check that evidence exists is Python's; whether it supports the statement is judged
   by Haiku only.
4. **Validation** as in section 7. Release rule: only status `kept` is released. Flags in `validation.BLOCKING_FLAGS`
   (`qualifications_incomplete`, `answer_not_itemised`) move the question to the private review queue
   (`needs_review`). The closed-book result and the blind-answer flags are diagnostics only. When the single-paper
   check shows one paper is enough, `min_papers` is recorded as 1 (`cross_paper.min_papers_from_evidence` keeps the
   evidence-based value); when the check is inconclusive, `cross_paper.needed_to_answer` says so.
5. **Select** (`benchmark.select`): at most N kept questions are released. Kept questions cut by the cap are listed
   in the manifest (`counts.questions_retained_not_released`); they are validated, not rejected, and are not public.

The run manifest holds `code_version` (git describe, commit, dirty flag and a hash of all kgbench sources and
prompts) because `kgbench/` may be uncommitted.

## 6. Validation (stage 5: `validation.py`; batched, kept as it is) and the audit gate

Per question, in this order:
1. **`blind_answer`** (effort low). Inputs: all papers and the question; nothing else, ever, retries included. Output: answer, quotes and verdict if asked. Python locates the quotes.
2. **`compare_coverage`** (effort low). Inputs: the question, the gold required propositions and verdict, and the blind answer. Output per required proposition: covered yes/partly/no; also the verdict agreement and whether the answer contradicts gold.
3. **`judge_gold`** (effort low). Inputs: the question, the gold and the gold evidence passages. Output: unambiguous, gold_supported_by_passages, qualifications_needed_kept.
4. **Disagreement and the one gold repair.** Blind disagreement is a diagnostic. Gold the passages do not support, a blind
   answer that contradicts it, or a reference answer with sentences no evidence item states: ONE focused gold repair
   (`repair_gold`), then a fresh comparison and judgement. Still unsupported or contradicted: `needs_review` in
   `private/review_queue.json`, never released. Ambiguous gold is `rejected`.
5. **`closed_book`** (effort low). Asks for a genuine best-effort answer with no papers, compared by `compare_coverage`. A full match sets the flag `guessable`. That alone is not a rejection; `select` prefers non-guessable questions.
6. **Duplicates** (Python): the later one is rejected.

A validation call that fails its bounded repairs rejects only that question (`validation_failed`); a failed
closed-book batch only sets `closed_book_unavailable` on its questions.

Calls are batched (blind 5, compare 5, judge 4, closed book 5 questions per call; a malformed item is asked again alone).

`select(validated, gold, n)` releases only `kept` questions, at most n:
- diversity over category and target papers;
- non-guessable first;
- at most 20% plain `factual` lookups;
- fewer than n is fine; fewer than `cfg.min_kept` (8) gives manifest status `insufficient_questions`. Eight kept
  questions are an operational floor, not evidence of a good benchmark: quality is judged by inspection.

The report counts kept, rejected (by reason) and queued, and states that Haiku agreement is not proof of validity.

The audit (`audit.audit`) runs at the end of `generate._write_outputs`: a failing check sets manifest status
`integrity_failed` (never `ok`), with `integrity_failed_checks`.

## 7. Generation run (`generate.py`)

- Stages, each wrapped in `cached` with full inputs: `world` → `briefs` → `papers` → `integrity` → `qf_candidates` →
  `qf_gold` → `validated`; then select, write, audit (all Python).
- On any exception it writes `private/manifest.json` (`status: "failed"`, `failed_stage`, error, events, calls log, usage by
  stage, artifacts so far, `failure_details.json`) and re-raises.
- On success: public papers, `questions.json`, README; private idea, study.json/ttl, world_review, integrity, briefs, ledger
  (evidence of the released gold), gold, validated, validation, review queue, manifest. Manifest `status`: `ok`,
  `insufficient_questions` (fewer than `min_kept`) or `integrity_failed` (audit).
- Manifest: model, prompt versions, code version, settings, usage by stage (new vs replayed calls, tokens, cost),
  seconds per stage, counts (propositions by type, world review issues and resolved, integrity issues by kind and resolved,
  questions kept and rejected by reason).
- CLI: `--idea`, `--options` (JSON), `--out`, `--papers`, `--questions`, `--candidates`, `--workers`, `--total-budget`,
  `--budgets`, and `--fixture` / `--keep-candidates` for the downstream stages on human-approved papers.

## 8. Failure boundaries

| Scope | Fails the collection | Fails only the item |
|---|---|---|
| World | a Python issue after the call's retries; a review issue the one repair left open; repair reply unusable | — |
| Paper | an integrity issue left after the one repair or found by the recheck; a `check_paper` failure | a malformed issue item of the checker (recorded as `unusable_items`) |
| Question or gold | invalid envelope after retries; infrastructure errors; token budget exceeded | malformed candidate, invalid gold, failed validation call, duplicate, blind disagreement (review queue) |
| Collection | audit failure (`integrity_failed`) | fewer than `min_kept` questions: `insufficient_questions`, outputs still written |
