"""The export itself: check everything, then write the seed and the dataset (or nothing).

    report = export(world, papers, questions, seed_dir, dataset_dir, gold=None)   # raises ExportError

Writes (contract.md, "Export"):
  <seed_dir>/papers/<P>.md     the paper text
  <seed_dir>/papers/<P>.json   the checked paper (paper schema: text, paragraphs, spans and numbers with char
                               positions into the .md, Python str indexes, end exclusive)
  <seed_dir>/world.json        the world, unchanged
  <seed_dir>/facts.jsonl       one row per world fact, plus "paper" (resolved via its study) and "spans": every
                               place it is written [{paper, start, end, form, ...}]
  <dataset_dir>/questions.jsonl  {id, split, type, question, papers, facts}
  <dataset_dir>/gold.jsonl       {id, type, answer, not_reported, papers, facts}
  <dataset_dir>/manifest.json    {"format": "export-1", counts, sha256 of every file written, checks run}
Gold is recomputed from the facts (gold.py). When a gold file is given (phase 4's), every answer key it has must
equal the recomputed one, else the export stops.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from paperfactory.export import checks
from paperfactory.export.gold import NOT_REPORTED, TYPES, answer_for, facts_by_id, paper_of, same_answer

SPLITS = ("practice", "locked")
QUESTION_KEYS = ("id", "split", "type", "question", "papers", "facts")


class ExportError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__(f"{len(problems)} problem(s):\n" + "\n".join(f"- {p}" for p in problems))
        self.problems = problems


def check_questions(questions: list[dict[str, Any]], world: dict[str, Any]) -> list[str]:
    probs = []
    ids = [q.get("id") for q in questions]
    for d in sorted({i for i in ids if ids.count(i) > 1}):
        probs.append(f"question id {d} is used twice")
    facts = facts_by_id(world)
    for q in questions:
        for k in QUESTION_KEYS:
            if k not in q:
                probs.append(f"{q.get('id')}: missing {k}")
        if q.get("type") not in TYPES:
            probs.append(f"{q.get('id')}: type {q.get('type')!r} is not one of {', '.join(TYPES)}")
        if q.get("split") not in SPLITS:
            probs.append(f"{q.get('id')}: split {q.get('split')!r} is not practice or locked")
        for p in q.get("papers", []):
            if p not in world.get("papers", {}):
                probs.append(f"{q.get('id')}: paper {p} is not in the world")
        for f in q.get("facts", []):
            if f not in facts:
                probs.append(f"{q.get('id')}: fact {f} is not in the world")
    return probs


def gold_rows(questions: list[dict[str, Any]], world: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    rows, probs = [], []
    facts = facts_by_id(world)
    for q in questions:
        ans, p = answer_for(q, world)
        probs += p
        nr = q["type"] in NOT_REPORTED
        papers = list(q.get("papers", []))
        if not nr:      # gold papers: the papers the answer's facts are written in (the cited-papers mark)
            homes = {paper_of(facts[f], world) for f in q.get("facts", []) if f in facts}
            papers = sorted(h for h in homes if h) or papers
        rows.append({"id": q["id"], "type": q["type"], "answer": ans, "not_reported": nr, "papers": papers,
                     "facts": list(q.get("facts", []))})
    return rows, probs


def compare_gold(made: list[dict[str, Any]], given: list[dict[str, Any]]) -> list[str]:
    probs = []
    by = {g["id"]: g for g in given}
    for m in made:
        g = by.pop(m["id"], None)
        if g is None:
            probs.append(f"{m['id']}: no row in the given gold")
            continue
        for k in ("type", "not_reported"):
            if k in g and g[k] != m[k]:
                probs.append(f"{m['id']}: given gold {k} {g[k]!r}, recomputed {m[k]!r}")
        for k, v in (g.get("answer") or {}).items():
            if k not in m["answer"]:
                probs.append(f"{m['id']}: given gold answer has {k!r}, which code does not compute for this type")
            elif not same_answer(v, m["answer"][k]):
                probs.append(f"{m['id']}: given gold {k} = {v!r}, recomputed from the facts {m['answer'][k]!r}")
    probs += [f"{qid}: in the given gold but not a question" for qid in by]
    return probs


def _jsonl(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=False) + "\n" for r in rows)


def _write_dir(target: Path, files: dict[str, str]) -> dict[str, str]:
    """Write `files` (relative path -> text) into a fresh temp dir next to `target`, then swap it in, so a failed
    write leaves the old export whole. Returns sha256 per file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".{target.name}-", dir=target.parent))
    sums = {}
    for rel, txt in sorted(files.items()):
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
        sums[rel] = hashlib.sha256(txt.encode("utf-8")).hexdigest()
    if target.exists():
        shutil.rmtree(target)
    tmp.replace(target)
    return sums


def export(world: dict[str, Any], papers: dict[str, dict[str, Any]], questions: list[dict[str, Any]],
           seed_dir: Path, dataset_dir: Path, gold: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    seed_dir, dataset_dir = Path(seed_dir), Path(dataset_dir)
    probs = checks.no_pfbench(seed_dir, dataset_dir) + check_questions(questions, world)
    if probs:
        raise ExportError(probs)
    rows, gp = gold_rows(questions, world)
    probs = (gp + checks.papers(world, papers) + checks.placed(questions, world, papers)
             + checks.one_value(world, questions) + checks.absent_search(questions, world, papers))
    if gold is not None:
        probs += compare_gold(rows, gold)
    if probs:
        raise ExportError(probs)
    spans = checks.spans_by_fact(papers)
    fact_rows = []
    for f in world.get("facts", []):
        row = dict(f)
        if not row.get("paper") and paper_of(f, world):
            row["paper"] = paper_of(f, world)
        row["spans"] = spans.get(f["id"], [])
        fact_rows.append(row)
    seed_files = {"world.json": json.dumps(world, indent=1, ensure_ascii=False) + "\n",
                  "facts.jsonl": _jsonl(fact_rows)}
    for pid, p in sorted(papers.items()):
        seed_files[f"papers/{pid}.md"] = p["text"]
        seed_files[f"papers/{pid}.json"] = json.dumps(p, indent=1, ensure_ascii=False) + "\n"
    data_files = {"questions.jsonl": _jsonl([{k: q[k] for k in QUESTION_KEYS} for q in questions]),
                  "gold.jsonl": _jsonl(rows)}
    seed_sums = _write_dir(seed_dir, seed_files)
    report = {"format": "export-1",
              "counts": {"papers": len(papers), "facts": len(fact_rows), "questions": len(questions),
                         "by_split": {s: sum(q["split"] == s for q in questions) for s in SPLITS},
                         "by_type": {t: n for t in TYPES if (n := sum(q["type"] == t for q in questions))}},
              "checks": ["no_pfbench", "questions", "gold_recomputed", "papers", "placed", "one_value",
                         "absent_search", *(["gold_matches_given"] if gold is not None else [])],
              "writers": sorted({str((p.get("writer") or {}).get("model")) for p in papers.values()
                                 if (p.get("writer") or {}).get("model")}),
              "seed_sha256": seed_sums}
    report["dataset_sha256"] = _write_dir(dataset_dir, data_files)
    (dataset_dir / "manifest.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return report


def load_inputs(world: Path, papers_dir: Path, questions: Path, gold: Path | None = None
                ) -> tuple[dict[str, Any], dict[str, dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]] | None]:
    """world.json; every <P>.json in papers_dir; questions as .jsonl or a .json list (or .yaml when PyYAML is
    installed); gold as .jsonl."""
    def rows(p: Path) -> list[dict[str, Any]]:
        txt = p.read_text(encoding="utf-8")
        if p.suffix in (".yaml", ".yml"):
            import yaml
            got = yaml.safe_load(txt)
            return got["questions"] if isinstance(got, dict) else got
        if p.suffix == ".json":
            got = json.loads(txt)
            return got["questions"] if isinstance(got, dict) else got
        return [json.loads(x) for x in txt.splitlines() if x.strip()]
    w = json.loads(Path(world).read_text(encoding="utf-8"))
    ps = {}
    for p in sorted(Path(papers_dir).glob("*.json")):
        if "." in p.stem:       # the writer run's side files (<P>.log.json, <P>.checks.json) are not papers
            continue
        obj = json.loads(p.read_text(encoding="utf-8"))
        ps[obj.get("paper") or p.stem] = obj
    return w, ps, rows(Path(questions)), rows(Path(gold)) if gold else None
