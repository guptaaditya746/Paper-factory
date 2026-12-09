# kgbench: the knowledge-guided paper and benchmark generator

The main system of the paper factory. From one research idea it writes a small collection of made-up papers and a
question set with semantic gold (reference answer, required propositions, evidence sets). Five stages:

1. **Compact world** (`study.py`): Haiku writes the scientific content of every paper (propositions with a status,
   designs, measurements, descriptive tables, links between papers, what each paper promises). One complete review and
   one focused repair; Python checks structure and arithmetic. A material issue left after the repair stops the run.
2. **Knowledge-guided papers** (`papers.py`): Python builds each paper's brief and renders the tables (grids with units,
   sizes and differences, all numbers from the world); Haiku writes the prose and may not add scientific claims.
3. **Integrity** (`integrity.py`): one check per paper. Each issue is `material` (changes meaning or correctness) or
   `minor`, and `introduced_by_repair` or `pre_existing`. Material issues get one paragraph repair, then one
   sentence-level correction, each followed by a recheck. Minor issues are only recorded.
4. **Question-first semantic gold** (`benchmark.py`): questions are written from the finished papers, then minimal and
   sufficient gold with AND/OR evidence sets. Python builds exact evidence spans and checks every reference.
5. **Validation and audit** (`validation.py`, `audit.py`): batched blind answering, coverage comparison, gold judging,
   one gold repair, closed-book test. Then a deterministic export audit with 8 checks (see CONTRACT.md section 6).

All LLM work is `claude-haiku-5-5`. Python does ids, schemas, derived numbers, tables, quote offsets, references and
every structural check. Data shapes and rules: `CONTRACT.md`. Ideas adopted from other projects: `REFERENCES.md`.
Results: `reports/final/` (thesis repo), mainly `scientific_richness.md` and `simplification_results.md`.

    cd services/paper-factory
    uv run python -m paperfactory.kgbench.generate --idea "..." --options '{"citation_errors": 1}' \
        --out ../../runs/kgbench/RUN
    uv run python -m paperfactory.kgbench.generate --correct RUN_DIR --issues '{"PaperA": ["P085"]}' --out NEW_DIR
    uv run python -m paperfactory.kgbench.audit RUN_DIR --md audit.md
    uv run pytest -q src/paperfactory/tests/kgbench

Other options: `--fixture DIR` (only stages 4-5 on given papers), `--keep-candidates`, `--papers N`, `--questions N`,
`--candidates N`, `--workers N`, `--budgets '{"blind": 400000}'` (per stage prefix).

**Budget.** `--total-budget` (new tokens, in + out) defaults to 2,000,000 for the whole collection. It also covers a
resume: running again into the same folder counts the tokens already in `private/calls.jsonl`. Every stage is cached by
content, so a resume only pays for what changed.

**Status** (`private/manifest.json`): `ok`; `development_only` (a paper keeps a material defect, so the audit check
`paper_integrity` fails and the collection is never labelled verified); `insufficient_questions` (fewer than 8 kept);
`integrity_failed` (another audit check failed); `failed` (a stage raised; the manifest names the stage and keeps the
artifacts so far).

| Module | Stage |
|---|---|
| `study.py` | vocabulary from `ontology/ontology.ttl`, validate_study, review_world, repair_world, build_world, to_ttl |
| `papers.py` | render_tables, briefs, check_paper, check_citations, generate_papers (the writer), passages, local repair |
| `integrity.py` | severity-based check, repair, sentence-level correction, `correct_recorded` |
| `benchmark.py` | questions_from_papers, gold_from_passages, evidence records, gold repair, select |
| `validation.py` | blind answer, coverage, gold judge, closed book, review queue, public_questions |
| `audit.py` | export audit, run at the end of every generation |
| `generate.py` | CLI and `generate_collection` |

**Output.** `public/` (papers, `questions.json`, README) is all an evaluated system may see. `private/` holds idea,
study (`study.json`/`study.ttl`), world_review, integrity, briefs, ledger, gold, validation, review queue, manifest,
`calls.jsonl` (Haiku cache) and `stages/`.

**Example runs** in `runs/kgbench/`: `simplified_legal_003_fixed` (current reference collection), `simplified_legal_003`,
`simplified_legal_002` (earlier collection with N and PaperQA2 downstream results), `dev_clarify_002`, `dev_qpp_002`,
`dev_neardup_002` (development checks), `curated_fixture_b`, `baseline_practice_00*` (baselines).
