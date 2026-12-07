"""A hand-made fixture: 2 papers, 3 questions (lookup, effect over two studies, near_miss).

    python -m paperfactory.export.tests.fixture OUT_DIR   writes OUT_DIR/{world.json, papers/P1.json, P2.json,
                                                          questions.jsonl}

The papers are short hand-written Markdown; their spans and number positions are found by code here, the way the
check step records them for real papers.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

WRITER = {"model": "claude-haiku-5-5", "prompt": "fixture (hand-written)"}


def entity(eid: str, kind: str, name: str, aliases: list[str] | None = None, **fields: Any) -> dict[str, Any]:
    return {"id": eid, "kind": kind, "name": name, "aliases": aliases or [], "fields": fields, "new": kind == "method"}


def result(rid: str, study: str, subj: tuple[str, str], ds: str, measure: str, value: float, spread: float,
           setting: dict[str, Any], questions: list[str], role: str = "evidence") -> dict[str, Any]:
    return {"id": rid, "kind": "result", "role": role, "questions": questions if role == "evidence" else [],
            "study": study, "about": {subj[0]: subj[1], "dataset": ds}, "measure": measure, "value": value,
            "spread": spread, "unit": "", "without": None, "decimals": 3, "setting": setting}


def world() -> dict[str, Any]:
    ents = [entity("E1", "method", "FlexRank"), entity("E2", "baseline", "BM25"),
            entity("E3", "dataset", "TREC DL 2019", ["DL19", "TREC Deep Learning 2019"]),
            entity("E4", "dataset", "Robust04"), entity("E5", "measure", "nDCG@10", higher_is_better=True),
            entity("E6", "measure", "MRR@10", higher_is_better=True)]
    near = result("R5", "S2", ("method", "E1"), "E4", "E6", 0.512, 0.006, {"depth": 1000}, [], role="distractor")
    near.update({"near_miss_of": "Q3", "differs_in": ["measure"]})
    return {
        "format": "paperbuilder.world/1", "dataset": "webis-fixture", "seed": 7,
        "schema": {"kinds": {}, "result_about": ["method", "baseline"], "measure_kind": "measure"},
        "entities": {e["id"]: e for e in ents},
        "papers": {"P1": {"id": "P1", "title": "FlexRank: Learning When to Stop Re-ranking", "authors": ["A. Weber"],
                          "year": 2025, "venue": "SIGIR", "studies": ["S1"], "cites": [], "questions": ["Q1", "Q2"]},
                   "P2": {"id": "P2", "title": "Deeper Re-ranking with FlexRank", "authors": ["J. Kiesel"],
                          "year": 2026, "venue": "ECIR", "studies": ["S2"], "cites": ["P1"], "questions": ["Q2", "Q3"]}},
        "studies": {"S1": {"id": "S1", "paper": "P1", "year": 2025, "runs": 5, "question": "Q2"},
                    "S2": {"id": "S2", "paper": "P2", "year": 2026, "runs": 5, "question": "Q2"}},
        "facts": [
            result("R1", "S1", ("method", "E1"), "E3", "E5", 0.672, 0.004, {"depth": 100}, ["Q1", "Q2"]),
            result("R2", "S1", ("baseline", "E2"), "E3", "E5", 0.506, 0.0, {"depth": 100}, ["Q2"]),
            result("R3", "S2", ("method", "E1"), "E3", "E5", 0.689, 0.005, {"depth": 1000}, ["Q2"]),
            result("R4", "S2", ("baseline", "E2"), "E3", "E5", 0.506, 0.0, {"depth": 1000}, ["Q2"]),
            near,
            {"id": "F1", "kind": "not_reported", "role": "not_reported", "questions": ["Q3"],
             "about": {"method": "E1"}, "measure": "E5", "dataset": "E4"},
        ],
        "questions": [],
    }


P1 = """# FlexRank: Learning When to Stop Re-ranking

## Abstract

We present FlexRank, a cross-encoder re-ranker that learns when further re-ranking stops paying off.

## Experimental Setup

We re-rank the top 100 BM25 results of TREC DL 2019 and report nDCG@10, averaged over five runs.

## Results

On TREC DL 2019, FlexRank reaches an nDCG@10 of 0.672, against 0.506 for BM25 alone.

| Method | nDCG@10 |
|---|---:|
| BM25 | 0.506 |
| FlexRank | 0.672 |

Table 1: Re-ranking the top 100 BM25 results of TREC DL 2019.
"""

P2 = """# Deeper Re-ranking with FlexRank

## Abstract

We study FlexRank when it re-ranks a deeper candidate list and on a second collection.

## Results

With the top 1000 BM25 results of TREC DL 2019, FlexRank scores an nDCG@10 of 0.689, while BM25 stays at 0.506.

On Robust04 we report only early precision: FlexRank reaches an MRR@10 of 0.512.
"""


def _at(text: str, needle: str, after: str = "") -> tuple[int, int]:
    s = text.index(needle, text.index(after) if after else 0)
    return s, s + len(needle)


def paper(pid: str, w: dict[str, Any], text: str, places: list[tuple[str, str, str, str]]) -> dict[str, Any]:
    """places: (fact id, sentence or table row that states it, the number inside it, section)."""
    spans, numbers = [], []
    for i, (fid, unit, number, section) in enumerate(places, 1):
        s, e = _at(text, unit)
        form = "table" if unit.startswith("|") else "sentence"
        spans.append({"kind": "fact", "id": fid, "part": None, "form": form, "section": section,
                      "paragraph": f"{section}-1", "level": "explicit", "questions": [], "start": s, "end": e,
                      **({"table": "T1"} if form == "table" else {})})
        ns, ne = _at(text[s:e], number)
        numbers.append({"placeholder": f"N-{i}", "fact": fid, "field": "value", "section": section,
                        "paragraph": f"{section}-1", "start": s + ns, "end": s + ne,
                        **({"table": "T1"} if form == "table" else {})})
    meta = w["papers"][pid]
    return {"format": "paperbuilder.paper/1", "paper": pid, "title": meta["title"], "authors": meta["authors"],
            "year": meta["year"], "venue": meta["venue"], "plan_sha256": "0" * 64, "writer": WRITER, "status": "ok",
            "problems": [], "repairs": [], "text": text, "paragraphs": [], "spans": spans, "numbers": numbers,
            "references": [{"number": 1, "paper": "P1"}] if pid == "P2" else []}


def papers(w: dict[str, Any]) -> dict[str, dict[str, Any]]:
    s1 = "On TREC DL 2019, FlexRank reaches an nDCG@10 of 0.672, against 0.506 for BM25 alone."
    s2 = "With the top 1000 BM25 results of TREC DL 2019, FlexRank scores an nDCG@10 of 0.689, while BM25 stays at 0.506."
    return {
        "P1": paper("P1", w, P1, [("R1", s1, "0.672", "results"), ("R2", s1, "0.506", "results"),
                                  ("R1", "| FlexRank | 0.672 |", "0.672", "results"),
                                  ("R2", "| BM25 | 0.506 |", "0.506", "results")]),
        "P2": paper("P2", w, P2, [("R3", s2, "0.689", "results"), ("R4", s2, "0.506", "results"),
                                  ("R5", "FlexRank reaches an MRR@10 of 0.512.", "0.512", "results")]),
    }


QUESTIONS = [
    {"id": "Q1", "split": "practice", "type": "lookup",
     "question": "What nDCG@10 does FlexRank reach on TREC DL 2019 when it re-ranks the top 100 BM25 results?",
     "papers": ["P1"], "facts": ["R1"]},
    {"id": "Q2", "split": "locked", "type": "effect",
     "question": "Does FlexRank improve nDCG@10 over BM25 on TREC DL 2019? Say how many studies show a gain.",
     "papers": ["P1", "P2"], "facts": ["R1", "R2", "R3", "R4"], "spec": {"method": "E1"}},
    {"id": "Q3", "split": "locked", "type": "near_miss",
     "question": "What nDCG@10 does FlexRank reach on Robust04?",
     "papers": ["P2"], "facts": ["F1"], "spec": {"near": "R5"}},
]


def write(out: Path) -> Path:
    out = Path(out)
    w = world()
    (out / "papers").mkdir(parents=True, exist_ok=True)
    (out / "world.json").write_text(json.dumps(w, indent=1) + "\n", encoding="utf-8")
    for pid, p in papers(w).items():
        (out / "papers" / f"{pid}.json").write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8")
    (out / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in QUESTIONS), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(write(Path(sys.argv[1])))
