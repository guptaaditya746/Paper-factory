# kgbench internal contract, version 3 (9 Dec 2026)

Shared by every module. Version 3 adds one content policy, paper contracts, passage selection, per-item failure and
local paper repair (see `reviews/pilot_round1_report.md` for the pilot evidence behind it). Supersedes v1, whose failures are recorded in `../../../../../../reviews/` (repo root `reviews/`).
Package `paperfactory.kgbench` (in `services/paper-factory/src/`). Tests in `src/paperfactory/tests/kgbench/`.
Run tests with `cd services/paper-factory && uv run pytest -q src/paperfactory/tests/kgbench`.

## 0. Principles

- **Haiku only.** All LLM calls go through `llm.ask_json`, `llm.ask_items` or `llm.ask_text`; `Config` refuses non-Haiku models.
- **One content policy** (`prompts/_policy.md`, filled into every `{{policy}}`): the study controls *controlled scientific
  commitments* (findings, results, values, definitions, distinctions, hypotheses, method choices, limitations,
  contributions, conclusions, claims about cited papers); *permitted elaboration* (reasons, examples, explanations,
  arguments, background, framed implications) and *free narrative* are never defects. A new controlled commitment
  is never elaboration, even when it agrees with the study: it is removed or corrected locally, or the paper fails.
  The writer, the claim checker and the paper repair use the same text; no stage adds rules of its own.
- **Corpus integrity is separate from annotation.** Only missing required contributions and material defects
  repair or fail a paper; a missing optional annotation only makes that knowledge unusable as gold (section 5).
- **Failure boundaries** (section 10): an item fails alone; missing verification is never success.
- **Python checks, Haiku interprets.** Python does arithmetic, ids, offsets, hashes, tables, set logic and routing.
- **No shape is mandatory.** A collection needs:
  - none of: competing hypotheses, causal explanations, experiments, measurements, numbers, improvements, citation errors, contradictions;
  - no fixed paper roles (original/follow-up/synthesis).
  The only general rule is that the papers are scientifically coherent and meaningfully related, in a way the research idea suggests. Nothing in a prompt, validator, template or example may require more than that.
- **Qualitative knowledge is first class.** A proposition needs no design, measurement or number.
- **Localized calls.** Give each call the complete context it needs (never truncated) and nothing it doesn't (one paper, not the collection, when the task is about one paper).
- **Nothing is silently cut.** No `[:N]` on scientific content in any prompt. If something is too big, split the task.
- **Prompts.**
  - Follow `docs/prompt-writing.md`: one atomic task, explicit inputs, an exact JSON output schema, short examples, rules.
  - Examples must come from fields other than information retrieval and must be clearly marked as illustrations.
  - Old prompt versions live in `prompts/v1/` and are never loaded.
- **Effort.** Generation and writing calls use `effort=None` (the default). Verification, review and comparison calls use `effort="low"`.
- **Stage cache.** Use `llm.cached(cfg, name, inputs, make, prompts=[...])`. The key holds the stage's own prompt
  versions (plus the policy), the model, the ontology and `inputs`, which must contain every upstream value and
  setting the stage reads. Changing one prompt re-runs only the stages that use it and those downstream.
- **Cost control.** Per-stage retries (`Config.retries_by_stage`) and budgets of new tokens (`Config.budgets`,
  exceeded = `StageError`). Usage separates replayed calls (reply cache, free) from new calls and the API's
  prompt-cache reads.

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

## 2. Data shapes

### idea
`{"text": str, "options": {...}}`

Options are free user wishes, e.g. `{"citation_errors": 1, "focus": "..."}`. They are passed verbatim to the plan, knowledge, brief, writing and question prompts.

### plan (`study.plan_study`, one Haiku call)
```
{"problem": str,
 "approach": str,              # what kind of research fits the idea (experimental, conceptual, qualitative, survey, mixed...) and why
 "concepts": [str],
 "papers": [{"id":"PaperA","title":str,"year":int,"role":str,     # role: short free text, e.g. "proposes the first taxonomy"
             "contribution":str,  # what the paper DOES (proposes / compares / applies / measures), not what it proves
             "method":str,        # how the paper works: experiment, annotation study, conceptual analysis, case study, survey...
             "promises":[{"kind":"measured|qualitative|conceptual|synthesis","what":str}]}],  # one or more, not exclusive
 "links": [{"from":"PaperB","to":"PaperA","kind":<paper link>,"note":str}],
 "question_opportunities": [str]}
```
Python rules:
- exactly `cfg.n_papers` papers with unique ids (`[A-Za-z][A-Za-z0-9]*`), oldest first, integer years, and non-empty, distinct contributions;
- links are valid (both papers exist, `to` is earlier, the kind is in the vocabulary, no duplicate pairs);
- the undirected link graph connects all papers;
- every paper has one or more promises, at most one per kind; titles carry no "Working title" prefix.

Nothing else is required.

### 2.1 Paper contract (`study.contract`, Python only)

The promises are what a paper says it delivers; they are chosen by Haiku from the idea and may be mixed. Python
derives the minimal contract from them; a paper that promises nothing of a kind is never asked for it.

| Promise | Met when the paper's knowledge has |
|---|---|
| measured | a design of the paper with measurements, and a Result or Observation tied to it with status established, refuted or inconclusive (negative and inconclusive findings count) |
| qualitative | a design of the paper, an Observation tied to it, and an Interpretation; no measurements needed |
| conceptual | a Definition or Distinction, or a proposed / hypothesised Hypothesis or Interpretation; no design needed |
| synthesis | AttributedClaims about the cited papers and an own Interpretation, Result or Contribution related to cited or attributed statements |

An unmet promise is the Python issue `contract` (blocking, repairable by ops). The propositions that meet a
promise (witnesses), the paper's Contribution and ResearchQuestion propositions and its AttributedClaims are
its **required** occurrences; all other occurrences are optional. The reviewer adds the semantic side as
`contribution_absent` (a role, contribution or promise says something specific the knowledge lacks).

Migration (`study.migrate_plan`): a plan without promises gets them from one `add_promises` call (nothing else
changes) and loses a "Working title:" prefix; the result must pass `check_plan`.

### study: the canonical representation is JSON

The study is `private/study.json`, and `study.ttl` is a deterministic export of it (`study.to_ttl`). There is no `from_ttl`, so no second editable copy exists.

```
{"id": "collection_001",
 "papers": [{"id","title","year","role","contribution","method","cites":[paper ids]}],   # copied from the plan by Python; cites = link targets
 "links":  [{"from","to","kind","note"}],                                              # copied from the plan by Python
 "entities": [{"id":"N1","kind":str,"name":str,"description":str}],   # kind is free text: method, dataset, annotator group, category, theory...
 "designs":  [{"id":"X1","paper":"PaperA","kind":str,"description":str,"entities":[entity ids],
               "baseline": {"subject": entity id, "condition": str} | null}],   # optional; any kind of study design, not only experiments
 "propositions": [{"id":"K01","type":<type>,"statement":str,"paper":"PaperA","design":"X1"|null,"scope":str,
                   "status":<status>,"relations":[{"rel":<relation>,"target":"K03"}],
                   "attributes_to":"PaperA"|null, "about":"K05"|null, "fidelity":<fidelity>|null}],  # last three: AttributedClaim only
 "measurements": [{"id":"V1","design":"X1","subject":entity id,"context":entity id|null,"condition":str,
                   "measure":entity id,"value": number | str}],     # optional; value may be a short text (e.g. a category label)
 "derived": [{"id":"D1","kind":"difference","design":"X1","measure":id,"context":id|null,
              "inputs":["V3","V1"],"baseline":"V1","value":float}]}   # Python only: numeric value minus the baseline row's value
```

Haiku writes `entities`, `designs`, `propositions` and `measurements`. Python adds `id`, `papers`, `links` and `derived`.

`study.validate_study(study) -> list[Issue]` returns only Python issues (section 3). The rules:
1. Ids are well formed and unique: N\d+, X\d+, K\d+ (two digits or more), V\d+, D\d+. All references resolve.
2. Types, statuses, relations, link kinds and fidelity come from the vocabulary. No relation points to itself.
3. `design` and `measurements` are optional everywhere. A measurement's `subject`, `context` and `measure` are entities of its design's paper or of the study.
4. A design with a `baseline` gets derived differences, computed per (design, measure, context) group as row minus baseline row, for numeric values only.
5. AttributedClaim rules:
   - `attributes_to` is a paper that the claim's paper cites;
   - `about` is a non-attributed proposition of `attributes_to`;
   - `fidelity` is set.

   The other types have these three fields set to null.
6. Each paper has between 4 and 20 propositions. This is a size bound, not a shape rule.
7. Each link has at least one AttributedClaim in the citing paper about the cited paper, in any fidelity. A citation must carry some knowledge, or the brief has nothing to say about it.
8. The study has the plan's papers and links unchanged, except for contributions changed by repair.

There are no other collection-level rules. In particular, nothing requires hypotheses, limitations, a fidelity mix or measurements.

## 3. Issues, study review and localized repair (`study.build_study`)

An Issue is `{"key": str, "source": "python"|"review", "kind": str, "targets": [ids], "detail": str, "blocking": bool}`.
- **key**: Python computes it as `kind + ":" + ",".join(sorted(targets))`, or `"python:" + sha10(detail)` for Python issues without targets. Issue identity is the key.
- **blocking**: Python sets it from the kind table below; the reviewer never sets it. All Python issues are blocking.

Review kinds (prompt `review_study`, effort low; the reviewer gets the plan, the definitions and the items under review):

| kind | blocking | meaning |
|---|---|---|
| conflict_unexplained | yes | two propositions say incompatible things and no relation (contradicts, qualifies, competesWith, failsToReplicate) or limitation marks it |
| status_unsupported | yes | the status does not fit what the paper's own content supports (e.g. `established` with no design, observation or argument behind it) |
| measurement_mismatch | yes | a statement's number, direction or label disagrees with the measurements or derived values |
| attribution_mismatch | yes | the AttributedClaim's fidelity label does not describe how its statement relates to its `about` proposition |
| wrong_relation | yes | a relation asserts something its two propositions do not bear out |
| plan_conflict | yes | the knowledge contradicts the paper's planned contribution, method or a planned link |
| unclear_statement | no | vague wording that does not change what follows from the knowledge |
| missing_detail | no | a design or definition could say more, but nothing that follows depends on it |

The rules the reviewer is told:
- A Limitation, a rival Hypothesis, an `open` or `inconclusive` proposition, and an intentional non-accurate AttributedClaim are **not** conflicts.
- Judge each paper against its own role and method. A conceptual paper with no designs is normal.

The repair loop, at most `cfg.repair_rounds` (3) rounds:
1. **Generate.** `generate_knowledge` makes one call with the plan and options. Python finalizes it, then runs the Python checks and a full review.
2. **Repair.** While blocking issues remain and rounds are left:
   - `repair_study` (effort default) gets the complete study, the blocking issues, the direct dependents of each target, the issue keys already resolved ("do not reintroduce") and the plan.
   - It returns `{"ops": [...]}`. Python applies the ops (`apply_ops`); items not named stay byte-identical.
3. **Ops:**
   - `{"op":"upsert","table":"propositions|designs|entities|measurements","item":{...}}`: replace by id or add.
   - `{"op":"remove","table":...,"id":...}`. Removing a proposition cascades: relations that target it are dropped, and AttributedClaims about it are removed.
   - `{"op":"set_contribution","paper":"PaperA","text":str}`.
4. **Re-check.** Python checks the whole study. The reviewer re-checks only the changed items plus their direct dependents (relations in and out, `about`, same design).
5. **Accept or reject.** Accept the new version only if all three hold:
   - at least one targeted blocking issue is resolved;
   - no previously resolved key reappears (oscillation);
   - fewer new blocking issues were introduced than were resolved.

   Otherwise keep the old version and tell the next round why the ops were rejected.
6. **Final pass.** When no blocking issue remains, run one final full review. New blocking issues there use any remaining rounds.
7. **Fallback.**
   - If blocking issues remain after the last round, remove the propositions they target, if each is optional: removal must leave every Python rule passing (rules 6 and 7 still hold). Then re-check with Python and one full review.
   - If anything blocking remains, raise `StageError("study", ...)`.
8. **Minor issues** (non-blocking kinds) never block. They are listed in the manifest.

Saved under `private/study_repair/`:
- `v0.json`, `v1.json`, … (every version, accepted or not, with its `accepted` flag);
- `issues.json`, the issue ledger: key → history of states per round, each `open`, `resolved` or `reintroduced`;
- `ops_N.json`;
- `best.json`, the latest accepted version (the resume point after a failed stage).

They are saved on success and on failure.

Python issue kinds added in v3: `contract` (section 2.1) and `leak` (printed text such as entity names,
measurement conditions or design descriptions contains the study's own ids; these reach the tables verbatim).
`build_study(plan, options, cfg, previous)` resumes from an earlier study whose papers and links equal the plan's:
its knowledge becomes version 0 and is reviewed and repaired like freshly generated knowledge.

## 4. Briefs and papers (`papers.py`)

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

## 5. Ledger: corpus integrity and evidence annotation (`annotations.py`)

An occurrence is a planned proposition as published in one paper, id `"<paper>:<proposition>"` (`PaperA:K05` role
`original`; an AttributedClaim K12 in PaperB is `PaperB:K12`, role `attribution`, `about` K05, `attributes_to`
PaperA). Each occurrence is **required** or optional (section 2.1) and ends in one **state**:
`verified` (Python rule below), `unsupported` (a valid judgement says it is not established as planned) or
`unverified` (no valid judgement: an invalid item, or an attribution whose original passages are unknown).

Per paper (oldest first by citation; independent papers in parallel):
1. **`verify_paper`** (effort low, per item): the numbered paper and the planned occurrences. Output per occurrence:
   status (full / partial / changed / contradicted / missing), `published_meaning`, `evidence_sets` of passage ids
   (alternatives; ids in one set establish it jointly). Unknown ids invalidate that item only. A required
   occurrence whose item stays invalid gets one more local verify call with only that occurrence.
2. **`check_support`** (effort low, per item, independent of the verifier): each set's passages with their
   paragraph; for attributions also the cited paper's sufficient passages. Output per set `establishes`
   yes/partly/no, and for attributions `published_fidelity` judged from passages only.
3. **`classify_claims`** (effort low): the numbered paper, its controlled commitments, its tables and the policy.
   Output: passages that are a `new_commitment` or a `contradiction`. Elaboration is not reported. A malformed item
   that may report a problem is never dropped: it is located by word overlap, else it blocks the paper (`unlocated`).
4. **Integrity problems** (Python): an occurrence published `changed` or `contradicted`; a required occurrence not
   verified (`required`, `fidelity`; `unverified` when there is no valid judgement); every claim from step 3.
   Optional occurrences that are missing, partial or unverified are recorded only.
5. **Local repair**, at most `cfg.paper_repair_rounds` (2) rounds: the target blocks are the blocks of the problem
   passages (a missing statement goes to the block with the highest word overlap). After splicing, only
   occurrences whose passages changed, or that were targeted, are judged again; the others keep their judgement
   with remapped offsets; `classify_claims` re-checks only the changed blocks and says whether each targeted claim
   is still present. A round is accepted only if it resolves at least one problem and introduces none (a reduced
   count is not enough); a rejected round's reason is fed back to the next.
6. **Removal fallback**: if only removable problems remain (new commitments, contradictions, changed optional
   statements, none required), Python deletes their sentences and re-checks as in step 5; accepted under the same rule.
7. A paper with any remaining problem fails the stage (`StageError` with problems, papers and the ledger).

Cross-paper consistency: a cited paper is final before its citers are checked, so every attribution is judged
against the final cited text; repairs of a citing paper never change a cited one.

`private/ledger.json`:
```
{"documents": {"PaperA": {"file","sha256","chars","version"}},
 "evidence": [{"id":"E001","paper_id","passage":"P012","doc_version","section","quote","start","end","sha256"}],
 "occurrences": [{"occurrence","knowledge_id","paper_id","role","required":bool,"state":"verified|unsupported|unverified",
    "intended","published_meaning","status","evidence_sets":[["E004"],["E005","E006"]],
    "support":[{"set","establishes","missing"}],"sufficient_sets":[["E004"]],"verified":bool,
    "about","attributes_to","planned_fidelity","published_fidelity":{"verdict","reason","original_sets"}|null}],
 "problems": {paper: {key: problem}},     # empty on success
 "repairs": [{"paper_id","round","targets","result","remaining"}]}
```
`verified` = status full, at least one sufficient set, and for an attribution published fidelity = planned
fidelity. Only verified occurrences are used for questions and gold.

`check_ledger(ledger, papers)`: quote = doc[start:end]; hashes match; each evidence passage id names that span in
the current document version; E-ids exist and belong to the right paper; sufficient ⊆ evidence sets; `verified`
and `state` follow the rule.

## 6. Questions and gold (`benchmark.py`)

**Questions** (`generate_questions`, one call):
- Inputs: the published papers, the verified occurrences (`published_meaning` only, never `intended`), the paper links and `question_opportunities`, and the options.
- The categories are a menu, not quotas: explanation, synthesis, claim_verification, citation_fidelity, methodology, conceptual, scope_limitations, contradiction_uncertainty, factual. Haiku uses only what the content supports.
- There is no question-wording regex.

Candidate: `{"id":"Q01","category","question","targets":[occurrence ids]}`. Categories are private: the public
`questions.json` holds only id and question. A malformed candidate is rejected alone (`ask_items`).

Python checks:
- targets are verified occurrences;
- no private ids in the question text, meaning the ids of this study, ledger E-ids and occurrence ids;
- no near-duplicates (token Jaccard over 0.6).

**Gold** (`generate_gold`, batched):
- Inputs: the question and the evidence passages of its target occurrences' `sufficient_sets`, with the surrounding paragraph and section. For a citation-fidelity question, also the original passages.
- Gold is derived from the published documents.
```
{"question_id","category","reference_answer":str,
 "verdict":"supported|contradicted|insufficient_support"|null,   # only for claim_verification / citation_fidelity
 "required_propositions":[{"id":"AP1","meaning":str,"evidence_sets":[["E005"],["E009","E010"]]}],
 "qualifications":[str], "unjustified_conclusions":[str],
 "occurrences":[occurrence ids], "min_papers": int, "papers_options": [[paper ids]]}
```

Python rules:
- every E-id exists;
- each required proposition's evidence sets are made of evidence from verified occurrences;
- `qualifications` and `unjustified_conclusions` are lists of strings;
- a citation_fidelity verdict equals the ledger's `published_fidelity` (accurate → supported, overstated → insufficient_support, inaccurate → contradicted). Python sets it and Haiku writes the explanation;
- `min_papers` is the minimum, over one chosen evidence set per required proposition, of the number of distinct papers;
- `papers_options` lists the paper sets that reach that minimum.

## 6b. Question-first path (default of the CLI; `generate._question_first`, `benchmark.*_qf`)

The default path since 9 Dec 2026 (`--ledger-questions` selects the old section 6 path, which never completed a
run). The ledger of section 5 is still built as the corpus-integrity check of the papers, but questions and gold
come from the published papers, not from verified occurrences.

1. **Candidates** (`questions_from_papers`, one call). Inputs: the published papers, the planned points of the study
   (`study_points`: hints, never evidence), the links, `question_opportunities` and the options. Output:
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

## 7. Validation (`validation.py`)

Per question, in this order:
1. **`blind_answer`** (effort low). Inputs: all papers and the question; nothing else, ever, retries included. Output: answer, quotes and verdict if asked. Python locates the quotes.
2. **`compare_coverage`** (effort low). Inputs: the question, the gold required propositions and verdict, and the blind answer. Output per required proposition: covered yes/partly/no; also the verdict agreement and whether the answer contradicts gold.
3. **`judge_gold`** (effort low). Inputs: the question, the gold and the gold evidence passages. Output: unambiguous, gold_supported_by_passages, qualifications_needed_kept.
4. **Disagreement.** If the blind answer disagrees (any required proposition `no`, or a verdict mismatch), run one fresh blind answer with the identical input under a different prompt (`blind_answer_retry`, which asks for careful re-reading with no hint) and compare again.
   - If it still disagrees, the question is `rejected` and added to `private/review_queue.json` with both answers.
   - If gold is unsupported or ambiguous, it is `rejected`.
5. **`closed_book`** (effort low). Asks for a genuine best-effort answer with no papers, compared by `compare_coverage`. A full match sets the flag `guessable`. That alone is not a rejection; `select` prefers non-guessable questions.
6. **Duplicates** (Python): the later one is rejected.

A validation call that fails its bounded repairs rejects only that question (`validation_failed`); a failed
closed-book batch only sets `closed_book_unavailable` on its questions.

`select(validated, gold, n)` releases only `kept` questions, at most n:
- diversity over category and target papers;
- non-guessable first;
- at most 20% plain `factual` lookups;
- fewer than n is fine; fewer than `cfg.min_kept` (8) gives manifest status `insufficient_questions`. Eight kept
  questions are an operational floor, not evidence of a good benchmark: quality is judged by inspection.

The report counts kept, rejected (by reason) and queued, and states that Haiku agreement is not proof of validity.

## 8. Generation run (`generate.py`)

- Stages, each wrapped in `cached` with full inputs: plan → study → briefs → papers → ledger → candidates → gold → validated → select.
- On any exception it writes `private/manifest.json` with:
  - `status: "failed"`, the failed stage and the error;
  - the stage events, the calls log and usage by stage;
  - every artifact produced so far.

  Then it re-raises.
- On success it writes the public papers, `questions.json` and README, plus private plan, study.json, study.ttl, briefs, ledger, gold, validation, the review queue and a manifest with `status: "ok"`.
- The manifest records:
  - the model, prompt versions, settings and options;
  - usage by stage (calls, cached, failed attempts, input, output and thinking tokens);
  - seconds per stage;
  - counts (propositions per type, designs, measurements, links by kind, occurrences verified, questions kept and rejected by reason, minor study issues).
- CLI: `--idea`, `--options` (JSON), `--out`, `--papers`, `--questions`, `--candidates`, `--workers`.

### 8.2 Reuse and migration

When the output folder holds an earlier run of the same idea: the plan goes through `migrate_plan`; the study is
resumed (section 3); papers are reused per section 4; the ledger and later stages run with the current code.
Every reuse is an event (`migrated`, `resumed`, `reused`) and listed under `reuse` in the manifest.

## 9. Stage contracts

| Stage | Inputs → outputs | Deterministic rules | Semantic rules (Haiku) | Blocking | Permitted variation | Repair boundary | Rejection |
|---|---|---|---|---|---|---|---|
| plan | idea, options → plan | `check_plan` | — | invalid plan after retries | method, roles, links, promises chosen freely | whole reply (retries) | stage fails |
| study | plan → study | `validate_study` incl. contract, leak | `review_study` kinds | blocking issue after repair and removal fallback | any shape meeting the promises | ops on named items; removal of targeted optional propositions | stage fails |
| briefs | study → briefs | Python only | — | — | — | — | — |
| papers | brief → paper | `check_paper` | — | invalid paper after retries | structure, wording, elaboration | whole reply (retries) | stage fails |
| ledger | papers, study → papers, ledger | passages, offsets, hashes, `verified`, states | verify, support, classify per item | an integrity problem left (section 5) | elaboration, narrative, optional statements left out | target blocks only; removal of non-required passages | paper fails → stage fails |
| candidates | papers, verified occurrences → candidates | targets verified, no ids, no duplicates | — | invalid envelope | categories as content supports | per item | candidate dropped (logged) |
| gold | candidate, its passages → gold | ids, pools, sets, verdicts, min_papers | — | — | — | per batch, then per question | question dropped (logged) |
| validated | papers, gold → statuses | duplicates, Python gold checks | blind answer, coverage, judge, closed book | — | — | one blind retry | question rejected / review queue |
| select | validated → released | factual cap, diversity, `min_kept` | — | — | — | — | status `insufficient_questions` |

## 10. Failure boundaries

| Scope | Fails the collection | Fails only the item |
|---|---|---|
| Study | blocking Python, review or contract issue left after repair and fallback | minor review issues (recorded) |
| Paper | a remaining integrity problem: required occurrence not verified, changed/contradicted statement, new commitment or contradiction not removed, unlocatable flagged claim | an optional occurrence missing, partial, unsupported or unverified (recorded, never gold) |
| Annotation item | — | invalid ids or shape: that item is rejected; a required one is retried locally once |
| Question or gold | invalid envelope after retries; infrastructure errors; token budget exceeded | malformed candidate, invalid gold, failed validation call, blind disagreement (review queue), duplicate |
| Collection | — | fewer than `min_kept` released questions: status `insufficient_questions`, outputs still written |

