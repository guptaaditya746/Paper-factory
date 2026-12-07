"""Code checks run before anything is exported. Each returns a list of problems in plain words (empty = pass).

    papers(world, papers)              each paper is "ok", its spans lie inside its text, each filled number reads
                                       back as its fact's value at the fact's decimals
    placed(questions, world, papers)   every fact a question needs has a span in one of the question's papers
                                       (plan pass bar: 100% of question facts found at their planned place)
    one_value(world, questions)        one value per (subject, dataset, measure, setting, without) unless the
                                       facts are a conflict question's
    absent_search(questions, world, papers)
                                       a not-reported question's (subject, measure, dataset) is in no result fact,
                                       and no sentence or table row of any paper names all three with a digit;
                                       an out_of_scope question's spec.name is in no paper text
    no_pfbench(seed_dir, dataset_dir)  the old `evqa seed pfbench` output is absent, so it cannot shadow this gold
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from paperfactory.export.gold import NOT_REPORTED, dataset_of, facts_by_id, paper_of, rounded, dec, subject_of

SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])|\n{2,}")


def _fmt(value: Any, decimals: int | None) -> str:
    return str(rounded(dec(value), decimals))


def papers(world: dict[str, Any], papers_: dict[str, dict[str, Any]]) -> list[str]:
    probs: list[str] = []
    facts = facts_by_id(world)
    for pid in world.get("papers", {}):
        if pid not in papers_:
            probs.append(f"{pid}: in the world but no checked paper file")
    for pid, p in papers_.items():
        if pid not in world.get("papers", {}):
            probs.append(f"{pid}: paper file has no paper in the world")
        if p.get("status") != "ok":
            probs.append(f"{pid}: status is {p.get('status')!r}, not ok")
        text = p.get("text") or ""
        if not text:
            probs.append(f"{pid}: empty text")
        for s in p.get("spans", []):
            if not 0 <= s["start"] < s["end"] <= len(text):
                probs.append(f"{pid}: span of {s['id']} [{s['start']}, {s['end']}) lies outside the text")
        for n in p.get("numbers", []):
            f = facts.get(n["fact"])
            if f is None:
                probs.append(f"{pid}: number {n.get('placeholder')} fills fact {n['fact']}, which is not in the world")
                continue
            if n["field"] not in f:
                probs.append(f"{pid}: number {n.get('placeholder')} fills field {n['field']} that {n['fact']} lacks")
                continue
            got, want = text[n["start"]:n["end"]], _fmt(f[n["field"]], f.get("decimals"))
            if got.replace("−", "-") != want:
                probs.append(f"{pid}: number for {n['fact']}.{n['field']} reads {got!r}, the fact says {want!r}")
    return probs


def spans_by_fact(papers_: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """fact id -> [{paper, start, end, form, table?, section, level?}] from the papers' fact spans and numbers."""
    out: dict[str, list[dict[str, Any]]] = {}
    for pid, p in sorted(papers_.items()):
        for s in p.get("spans", []):
            if s.get("kind") == "fact":
                row = {"paper": pid, "start": s["start"], "end": s["end"], "form": s.get("form"),
                       "section": s.get("section")}
                for k in ("table", "level", "part"):
                    if s.get(k) is not None:
                        row[k] = s[k]
                out.setdefault(s["id"], []).append(row)
        for n in p.get("numbers", []):
            row = {"paper": pid, "start": n["start"], "end": n["end"], "form": "number", "field": n["field"],
                   "section": n.get("section")}
            if n.get("table"):
                row["table"] = n["table"]
            out.setdefault(n["fact"], []).append(row)
    return out


def placed(questions: list[dict[str, Any]], world: dict[str, Any], papers_: dict[str, dict[str, Any]]) -> list[str]:
    probs: list[str] = []
    spans = spans_by_fact(papers_)
    facts = facts_by_id(world)
    for q in questions:
        need = [] if q["type"] in NOT_REPORTED else list(q.get("facts", []))
        near = (q.get("spec") or {}).get("near")
        if q["type"] == "near_miss" and near:
            need.append(near)
        for fid in need:
            f = facts.get(fid)
            home = paper_of(f, world) if f else None
            where = {s["paper"] for s in spans.get(fid, [])}
            if not where:
                probs.append(f"{q['id']}: fact {fid} is written nowhere (no span in any paper)")
            elif home and home not in where:
                probs.append(f"{q['id']}: fact {fid} belongs to {home} but is written only in {sorted(where)}")
            elif q["type"] not in NOT_REPORTED and not where & set(q.get("papers", [])):
                probs.append(f"{q['id']}: fact {fid} is in {sorted(where)}, none of the question's papers")
    return probs


def one_value(world: dict[str, Any], questions: list[dict[str, Any]]) -> list[str]:
    allowed = {fid for q in questions if q["type"] == "conflict" for fid in q.get("facts", [])}
    seen: dict[tuple, dict[str, Any]] = {}
    probs = []
    for f in world.get("facts", []):
        if f.get("kind") != "result":
            continue
        key = (subject_of(f), dataset_of(f), f["measure"], tuple(sorted((f.get("setting") or {}).items())),
               f.get("without"), tuple(sorted((k, v) for k, v in (f.get("about") or {}).items())))
        old = seen.setdefault(key, f)
        if old is not f and dec(old["value"]) != dec(f["value"]) and not {old["id"], f["id"]} <= allowed:
            probs.append(f"{old['id']} and {f['id']}: two values for one setting and no conflict question lists both")
    return probs


def _names(world: dict[str, Any], eid: str | None) -> list[str]:
    e = world.get("entities", {}).get(eid or "") or {}
    return [n for n in [e.get("name"), *(e.get("aliases") or [])] if n] or ([eid] if eid else [])


def _says(text: str, names: list[str]) -> bool:
    low = text.casefold()
    return any(re.search(rf"(?<![\w-]){re.escape(n.casefold())}(?![\w-])", low) for n in names)


def _units(text: str) -> list[str]:
    """Sentences, and each Markdown table row joined with its header row (the measure is often only there)."""
    out, header = [], None
    for block in re.split(r"\n{2,}", text):
        lines = block.splitlines()
        if lines and all(ln.lstrip().startswith("|") for ln in lines):
            header = lines[0]
            out += [f"{header} {ln}" for ln in lines[1:] if not re.fullmatch(r"[|\s:-]+", ln)]
        else:
            out += [s for s in SENTENCE.split(block) if s.strip()]
    return out


def absent_search(questions: list[dict[str, Any]], world: dict[str, Any], papers_: dict[str, dict[str, Any]]
                  ) -> list[str]:
    probs: list[str] = []
    facts = facts_by_id(world)
    for q in questions:
        if q["type"] == "out_of_scope":
            name = (q.get("spec") or {}).get("name")
            for pid, p in papers_.items():
                if name and _says(p.get("text", ""), [name]):
                    probs.append(f"{q['id']}: the out-of-scope name {name!r} is written in {pid}")
            continue
        if q["type"] not in NOT_REPORTED:
            continue
        nr = [facts[f] for f in q.get("facts", []) if facts.get(f, {}).get("role") == "not_reported"]
        for f in nr:
            subj, meas, ds = subject_of(f), f.get("measure"), dataset_of(f)
            for r in world.get("facts", []):
                if r.get("kind") == "result" and (subject_of(r), r.get("measure"), dataset_of(r)) == (subj, meas, ds):
                    probs.append(f"{q['id']}: result {r['id']} reports the pair the question says is not reported")
            names = [_names(world, subj), _names(world, meas), _names(world, ds)]
            for pid, p in sorted(papers_.items()):
                for unit in _units(p.get("text", "")):
                    if all(_says(unit, ns) for ns in names) and re.search(r"\d\.\d|\d%", unit):
                        probs.append(f"{q['id']}: {pid} may report it: {unit.strip()[:160]!r}")
    return probs


def no_pfbench(seed_dir: Path, dataset_dir: Path) -> list[str]:
    old = [p for p in (seed_dir / "gold", dataset_dir / "questions") if p.exists()]
    return [f"{p} exists: output of the old `evqa seed pfbench`; remove it, this export owns the gold" for p in old]
