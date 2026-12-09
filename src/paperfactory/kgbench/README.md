# kgbench: knowledge-guided synthetic corpus and benchmark

Idea → plan → study (private `study.ttl`) → briefs → 3 papers → verified evidence ledger → questions → semantic
gold → blind validation. All LLM work is `claude-haiku-5-5` (`KGBENCH_MODEL` to change). Python does checks,
arithmetic (`derived`), tables, quote offsets, hashes and references. Data shapes: `CONTRACT.md`. Ideas adopted
from other projects: `REFERENCES.md`.

    cd services/paper-factory
    uv run python -m paperfactory.kgbench.generate --idea "..." --options '{"citation_errors": 1}' \
        --out ../../runs/kgbench/collection_001
    uv run pytest -q src/paperfactory/tests/kgbench

| Module | Stage |
|---|---|
| `study.py` | vocabulary loaded from `ontology/ontology.ttl`, plan_study, check_plan, finalize, validate_study (Python issues), review_study (fixed kind table), apply_ops, dependents, build_study (local repair loop), to_ttl (export only) |
| `papers.py` | filename, render_tables, build_brief(s) (Python only), check_paper, generate_papers (cited papers first), repair_paper |
| `annotations.py` | locate, section_of, annotate (verify, independent check_support, find_unplanned, repair routing), check_ledger |
| `benchmark.py` | generate_questions (verified occurrences, private-id check), generate_gold (ledger-checked, fidelity verdict and min_papers by Python), select |
| `validation.py` | blind_answer(+retry), compare_coverage, judge_gold, closed_book, validate_benchmark (rejects and review queue), public_questions, report_md |
| `generate.py` | CLI (`--options` JSON) and `generate_collection`: every stage cached by content, failure manifest |

Output: `public/` (papers, questions.json, README) is all an evaluated system may see. `private/` holds
idea, plan, study.json (canonical) + study.ttl (export), `study_repair/` (versions, issue ledger, ops, best), briefs, ledger, gold, validation(.json/.md), manifest, calls.jsonl (Haiku cache, so
reruns are cheap) and `stages/` (cache keyed by prompt versions and upstream values: a change redoes that stage and everything after it). A failed run writes `manifest.json` with `status: failed`, the failed stage and the artifacts so far.
