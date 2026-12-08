"""Thin adapter: give an exported dataset the paper layout evqa and its baselines read.

    python -m paperfactory.export.evqa_layout --seed data/seed/webis --dataset data/dataset/webis

The export writes the paper texts only into the seed (<seed>/papers/<P>.md). evqa (backend/evqa/paths.py,
corpus.py) and the baselines read papers only from the dataset, as <dataset>/<P>/paper.md. This copies each
<seed>/papers/<P>.md there, unchanged. It writes nothing else (the questions stay in <dataset>/questions.jsonl).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def write_papers(seed_dir: Path, dataset_dir: Path) -> list[str]:
    """Copy every <seed_dir>/papers/<P>.md to <dataset_dir>/<P>/paper.md; returns the paper ids, sorted."""
    done = []
    for src in sorted(Path(seed_dir, "papers").glob("*.md")):
        if "." in src.stem:          # only <P>.md, no side files
            continue
        dest = Path(dataset_dir) / src.stem / "paper.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        done.append(src.stem)
    return done


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m paperfactory.export.evqa_layout", description=__doc__)
    p.add_argument("--seed", type=Path, required=True)
    p.add_argument("--dataset", type=Path, required=True)
    a = p.parse_args(argv)
    print(" ".join(write_papers(a.seed, a.dataset)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
