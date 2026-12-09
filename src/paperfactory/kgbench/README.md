# kgbench: knowledge-guided synthetic corpus and benchmark

Idea -> **world** (one generate, one complete review, one focused repair; private `study.json`/`study.ttl`) -> briefs ->
**papers** -> **integrity** (one check per paper, bounded repairs by severity) -> **questions and gold** (question-first,
semantic gold with AND/OR evidence sets) -> **batched blind validation** -> select -> audit gate. All LLM work is
`claude-haiku-5-5` (`KGBENCH_MODEL` to change). Python does ids, schemas, `derived` numbers, tables, quote offsets,
references, resolution decisions and every structural check; a material world issue left after the one repair stops the
run; a material paper defect left after the bounded repairs makes the collection `development_only` (never released as verified).
Data shapes and rules: `CONTRACT.md`. Ideas adopted from other projects: `REFERENCES.md`.

    cd services/paper-factory
    uv run python -m paperfactory.kgbench.generate --idea "..." --options '{"citation_errors": 1}' \
        --out ../../runs/kgbench/collection_001          # --total-budget defaults to 2,000,000 for the whole collection
    uv run pytest -q src/paperfactory/tests/kgbench

| Module | Stage |
|---|---|
| `study.py` | vocabulary from `ontology/ontology.ttl`, finalize, validate_study (incl. descriptive tables and pooled values), review_world, repair_world, apply_ops, changed_ids, build_world, to_ttl |
| `papers.py` | render_tables (grids with units, sizes and Δ; descriptive tables), single_values, length, build_brief(s), check_paper, check_citations, generate_papers (the writer), passages, repair_blocks |
| `integrity.py` | check_paper_integrity per paper: severity (material, minor) and origin of every issue; paragraph repair and recheck, sentence-level correction and recheck; `unresolved`, `correct_recorded`; `integrity.json` |
| `benchmark.py` | questions_from_papers, gold_from_passages (batched), evidence records, one gold repair, select |
| `validation.py` | batched blind_answer, compare_coverage, judge_gold, closed_book, validate_benchmark, review queue, public_questions |
| `audit.py` | release gate run at the end of `_write_outputs` |
| `generate.py` | CLI and `generate_collection`: every stage cached by content, failure manifest |

Output: `public/` (papers, questions.json, README) is all an evaluated system may see. `private/` holds idea, study,
world_review, integrity, briefs, ledger, gold, validation, manifest, `calls.jsonl` (Haiku cache) and `stages/` (cache keyed
by prompt versions and upstream values). A failed run writes `manifest.json` with `status: failed`, the failed stage and the
artifacts so far.
