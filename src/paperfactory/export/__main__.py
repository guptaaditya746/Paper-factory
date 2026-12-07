"""python -m paperfactory.export: see the package doc."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from paperfactory.export import ExportError, export, load_inputs


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m paperfactory.export", description=__doc__)
    p.add_argument("--world", type=Path, required=True)
    p.add_argument("--papers", type=Path, required=True, help="folder of checked paper <P>.json files")
    p.add_argument("--questions", type=Path, required=True, help=".jsonl, .json or .yaml")
    p.add_argument("--gold", type=Path, help="phase 4 gold.jsonl to check against the recomputed gold")
    p.add_argument("--seed-out", type=Path, required=True, help="e.g. data/seed/webis")
    p.add_argument("--dataset-out", type=Path, required=True, help="e.g. data/dataset/webis")
    a = p.parse_args(argv)
    world, papers, questions, gold = load_inputs(a.world, a.papers, a.questions, a.gold)
    try:
        rep = export(world, papers, questions, a.seed_out, a.dataset_out, gold)
    except ExportError as e:
        print(f"export stopped, nothing written. {e}", file=sys.stderr)
        return 1
    print(json.dumps({k: rep[k] for k in ("counts", "checks", "writers")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
