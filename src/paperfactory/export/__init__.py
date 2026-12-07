"""Export of the Webis made-up-paper benchmark (plan phase 6, contract.md "Export"): world + checked papers +
questions -> data/seed/webis/ and data/dataset/webis/. Code only; no model call; never runs the old
`evqa seed pfbench` question maker (checks.no_pfbench refuses to export next to its output).

    python -m paperfactory.export --world W.json --papers DIR --questions Q.jsonl [--gold G.jsonl] \
        --seed-out data/seed/webis --dataset-out data/dataset/webis

Questions input (one object per question; phase 3's approved list):
    {"id", "split": "practice"|"locked", "type", "question", "papers": [P ids], "facts": [fact ids],
     "spec": {...type-specific, see gold.py...}}
spec is not exported to questions.jsonl (it only drives the gold). Deviations from the contract: CONTRACT-NOTES.md.
"""
from paperfactory.export.build import ExportError, export, load_inputs  # noqa: F401
