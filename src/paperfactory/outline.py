"""Outline by code (PaperOrchestra's first step, without a model call): a donor's form card -> the paper's sections,
headings and word targets; and the check that an IR plan follows its card and its world.

- `sections(card, pages, words_per_page)`: the abstract (added by code) and the card's sections in order, each with
  its target words = share x (pages x words_per_page), shares renormalised over the card's sections.
- `make_plan(...)`: an IR plan (formats/plan.schema.json with `type`) from a card and what goes where by section
  kind (phase 4 fills `assign` from the questions; the toy input writes it by hand).
- `check(plan, world, card, tables, sheet, pool)`: plain-word problems (schema, card order, fact and table
  ownership, each table placed once, references, a brief without digits).
"""
from __future__ import annotations

import re
from typing import Any

from paperfactory import formats, ir
from paperfactory.text import numbers_in

WORDS_PER_PAGE = 550
ABSTRACT_WORDS = 170


def sid(i: int, kind: str) -> str:
    return "abstract" if kind == "abstract" else f"s{i}_{kind}"


def sections(card: dict[str, Any], pages: int, words_per_page: int = WORDS_PER_PAGE) -> list[dict[str, Any]]:
    total = max(pages * words_per_page - ABSTRACT_WORDS, 200)
    share = sum(s["share"] for s in card["sections"]) or 1.0
    out = [{"name": "abstract", "title": "Abstract", "kind": "abstract", "words": ABSTRACT_WORDS}]
    for i, s in enumerate(card["sections"], 1):
        out.append({"name": sid(i, s["kind"]), "title": s["title"], "kind": s["kind"],
                    "words": max(60, round(total * s["share"] / share))})
    return out


def make_plan(card: dict[str, Any], paper: str, type_: str, brief: str, pages: int,
              assign: dict[str, dict[str, list[str]]], tables: list[str], equations: int, algorithm: bool,
              references: list[str], tasks: dict[str, str] | None = None) -> dict[str, Any]:
    """assign: section kind -> {"facts": [...], "tables": [...], "discusses": [...]} (the first section of a kind
    gets it). Placements are sentences at level explicit; questions are filled by the plan step later."""
    used: set[str] = set()
    secs = []
    for s in sections(card, pages):
        a = assign.get(s["kind"], {}) if s["kind"] not in used else {}
        used.add(s["kind"])
        sec = dict(s, paragraphs=[{"id": s["name"], "placements": [
            {"fact": f, "form": "sentence", "level": "explicit", "questions": []} for f in a.get("facts", [])]}],
            tables=list(a.get("tables", [])), discusses=list(a.get("discusses", [])))
        if tasks and s["kind"] in tasks:
            sec["task"] = tasks[s["kind"]]
        secs.append(sec)
    return {"format": "paperfactory.plan/1", "paper": paper, "type": type_, "donor": card["id"], "pages": pages,
            "brief": brief, "tables": tables, "equations": equations, "algorithm": algorithm,
            "references": references, "sections": secs, "author_claims": []}


def table_numbers(plan: dict[str, Any]) -> dict[str, int]:
    """Table id -> its number in the paper: numbered in reading order of their placement."""
    out: dict[str, int] = {}
    for s in plan["sections"]:
        for t in s.get("tables", []):
            out.setdefault(t, len(out) + 1)
    return out


def fact_paper(world: dict[str, Any], f: dict[str, Any]) -> str | None:
    if f["kind"] == "result":
        return world["studies"].get(f["study"], {}).get("paper")
    return f.get("paper")


def check(plan: dict[str, Any], world: dict[str, Any], card: dict[str, Any], tables: dict[str, dict[str, Any]],
          sheet: dict[str, Any], pool: dict[str, dict[str, Any]]) -> list[str]:
    errs = [f"plan {plan.get('paper')}: {e}" for e in formats.validate(plan, "plan")]
    errs += [f"card {card.get('id')}: {e}" for e in formats.validate(card, "form")]
    errs += [f"settings {sheet.get('paper')}: {e}" for e in formats.validate(sheet, "settings")]
    if errs:
        return errs
    pid = plan["paper"]
    if pid not in world["papers"]:
        return [f"plan {pid}: no such paper in the world"]
    if plan["donor"] != card["id"]:
        errs.append(f"plan {pid}: donor {plan['donor']} but the card is {card['id']}")
    if card["type"] not in (plan["type"], "other"):
        errs.append(f"plan {pid}: a {plan['type']} paper on a {card['type']} card")
    want = [("Abstract", "abstract")] + [(s["title"], s["kind"]) for s in card["sections"]]
    got = [(s["title"], s["kind"]) for s in plan["sections"]]
    if got != want:
        errs.append(f"plan {pid}: sections {got} do not follow the card's order {want}")
    facts = ir.facts_by_id(world)
    for s in plan["sections"]:
        for p in s["paragraphs"]:
            for pl in p["placements"]:
                f = facts.get(pl["fact"])
                if f is None:
                    errs.append(f"plan {pid} › {s['name']}: unknown fact {pl['fact']}")
                elif f["kind"] not in ("result", "collection", "count", "test"):
                    errs.append(f"plan {pid} › {s['name']}: {pl['fact']} is a {f['kind']} fact; it is never written")
                elif fact_paper(world, f) != pid:
                    errs.append(f"plan {pid} › {s['name']}: {pl['fact']} belongs to {fact_paper(world, f)}")
    placed = [t for s in plan["sections"] for t in s.get("tables", [])]
    for t in plan["tables"]:
        if placed.count(t) != 1:
            errs.append(f"plan {pid}: table {t} is placed {placed.count(t)} times; place it once")
        if t not in tables:
            errs.append(f"plan {pid}: table {t} has no spec")
        elif tables[t]["paper"] != pid:
            errs.append(f"plan {pid}: table {t} belongs to {tables[t]['paper']}")
    for t in set(placed) - set(plan["tables"]):
        errs.append(f"plan {pid}: table {t} is placed but not in the plan's tables")
    for s in plan["sections"]:
        for t in s.get("discusses", []):
            if t not in plan["tables"]:
                errs.append(f"plan {pid} › {s['name']}: discusses {t}, which is not a table of the paper")
    for r in plan["references"]:
        if re.fullmatch(r"P\d+", r):
            if r not in world["papers"]:
                errs.append(f"plan {pid}: reference {r} is not a world paper")
            elif r not in world["papers"][pid]["cites"]:
                errs.append(f"plan {pid}: reference {r} is not in the world paper's cites")
        elif r not in pool:
            errs.append(f"plan {pid}: reference {r} is not in the reference pool")
    brief = plan["brief"]
    for n in sorted({n for e in world["entities"].values() for n in [e["name"], *e.get("aliases", [])]},
                    key=len, reverse=True):
        brief = brief.replace(n, " ")
    if numbers_in(brief):
        errs.append(f"plan {pid}: the brief holds a number; every number comes from a fact")
    kinds = [s["kind"] for s in plan["sections"]]
    if (plan["equations"] or plan["algorithm"]) and not ({"method", "collection"} & set(kinds)):
        errs.append(f"plan {pid}: equations or an algorithm need a method or collection section")
    for d in sheet["datasets"]:
        if world["entities"].get(d, {}).get("kind") != "dataset":
            errs.append(f"settings {pid}: {d} is not a dataset entity")
    for m in sheet["measures"]:
        if world["entities"].get(m, {}).get("kind") != "measure":
            errs.append(f"settings {pid}: {m} is not a measure entity")
    return errs
