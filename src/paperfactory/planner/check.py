"""Code checks of one fact proposal, and the propose -> check -> repair loop (at most 2 repairs).

    check_question(q) -> problems with the question itself (not sent to the model; the question must change)
    check(proposal, q, known) -> plain-word errors (empty = accepted)
    plan_question(q, known, proposer, max_repairs=2) -> {"question", "ok", "proposal", "errors", "attempts"}

What `check` enforces:
- schema (PROPOSAL_SCHEMA): keys, kinds, slots; no numeric `value`, `answer` or gold anywhere in a fact;
- names: every name a fact uses is a real pack name of the right kind or declared in `entities`; a declared name is
  new (not a pack name, not within fuzzy ratio 90 of one, not matched by a pack alias pattern); measures and tests
  are never invented; the question's own entity names are known or declared;
- ranges: inside the measure's bounds (0 <= low < high <= 1 for 0-1 measures), width 5-50% of the bound span;
  every result's dataset x measure has a range (pack, built-in user-study measure, or the proposal);
- paper slots and `about` kinds fit the paper type (comparison: systems; user study: conditions; notebook: runs);
  count groups sit in their paper type; a test is between two results of one paper and setting;
- difficulty: every evidence fact has D1-D4; aliases only at D2-D4; D4 names `relative_to` (a result of the same
  paper, dataset and measure); the question's difficulty equals its hardest fact's;
- question type: lookup 1 fact; effect per paper one method and one comparator result, or (spec.by + spec.base)
  two results of the method whose settings differ only in spec.by; best 2+ competitors of one dataset and measure;
  trend 3+ points along spec.by; list 2+ facts; conflict 2+ papers, same about, dataset and measure;
  absent/near_miss/out_of_scope a not_reported fact (optionally for one setting only), no trap reporting it, and a
  distractor (spec.near); one/several papers as the question says. Traps are results or counts (distractor)."""
from __future__ import annotations

import json
from typing import Any

import jsonschema
from rapidfuzz import fuzz

from paperfactory.planner.context import (ABOUT_BY_PAPER, ABOUT_KINDS, COUNT_FIELDS, COUNT_PAPER, ENTITY_KINDS,
                                          LEVELS, NOT_REPORTED, PAPER_TYPES, QUESTION_TYPES, STUDY_MEASURES, Known,
                                          measure_bounds, norm)

SETTING = {"type": "object", "additionalProperties": {"type": ["string", "number", "boolean"]}}
NAME = {"type": "string", "minLength": 1, "maxLength": 60}
SLOT = {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_-]{0,15}$"}
_FACT_COMMON = {"slot": SLOT, "paper": SLOT}
RESULT = {"type": "object", "required": ["slot", "kind", "paper", "about", "about_kind", "dataset", "measure"],
          "properties": {**_FACT_COMMON, "kind": {"const": "result"}, "about": NAME,
                         "about_kind": {"enum": list(ABOUT_KINDS)}, "dataset": NAME, "measure": NAME,
                         "setting": SETTING, "without": {"type": ["string", "null"]},
                         "difficulty": {"enum": [*LEVELS, None]}, "aliases": {"type": "array", "items": NAME},
                         "relative_to": {"type": ["string", "null"]},
                         "role": {"enum": ["evidence", "distractor", "prior"]},
                         "differs_in": {"type": "array", "items": {"type": "string"}},
                         "quotes": {"type": ["string", "null"]}},
          "additionalProperties": False}
COUNT = {"type": "object", "required": ["slot", "kind", "paper", "group", "field"],
         "properties": {**_FACT_COMMON, "kind": {"const": "count"}, "group": {"enum": list(COUNT_FIELDS)},
                        "of": {"type": ["string", "null"]}, "field": {"type": "string"}, "setting": SETTING,
                        "difficulty": {"enum": [*LEVELS, None]}, "aliases": {"type": "array", "items": NAME},
                        "role": {"enum": ["evidence", "distractor"]},
                        "differs_in": {"type": "array", "items": {"type": "string"}}},
         "additionalProperties": False}
TEST = {"type": "object", "required": ["slot", "kind", "paper", "between", "test"],
        "properties": {**_FACT_COMMON, "kind": {"const": "test"},
                       "between": {"type": "array", "items": SLOT, "minItems": 2, "maxItems": 2}, "test": NAME,
                       "difficulty": {"enum": [*LEVELS, None]}, "aliases": {"type": "array", "items": NAME},
                       "role": {"const": "evidence"}},
        "additionalProperties": False}
ABSENT = {"type": "object", "required": ["slot", "kind", "about", "about_kind", "dataset", "measure"],
          "properties": {"slot": SLOT, "kind": {"const": "not_reported"}, "about": NAME,
                         "about_kind": {"enum": list(ABOUT_KINDS)}, "dataset": NAME, "measure": NAME,
                         "paper": {"type": ["string", "null"]}, "role": {"const": "not_reported"},
                         "setting": SETTING},
          "additionalProperties": False}
FACT = {"type": "object", "required": ["kind"],
        "properties": {"kind": {"enum": ["result", "count", "test", "not_reported"]}},
        "allOf": [{"if": {"properties": {"kind": {"const": k}}}, "then": s}
                  for k, s in (("result", RESULT), ("count", COUNT), ("test", TEST), ("not_reported", ABSENT))]}
PROPOSAL_SCHEMA = {
    "type": "object", "required": ["question", "papers", "entities", "ranges", "facts", "traps", "spec"],
    "additionalProperties": False,
    "properties": {
        "question": {"type": "string"},
        "papers": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["slot", "type"], "additionalProperties": False,
            "properties": {"slot": SLOT, "type": {"enum": list(PAPER_TYPES)}}}},
        "entities": {"type": "array", "items": {
            "type": "object", "required": ["name", "kind"], "additionalProperties": False,
            "properties": {"name": NAME, "kind": {"enum": list(ENTITY_KINDS)},
                           "aliases": {"type": "array", "items": NAME}}}},
        "ranges": {"type": "array", "items": {
            "type": "object", "required": ["dataset", "measure", "low", "high"], "additionalProperties": False,
            "properties": {"dataset": NAME, "measure": NAME, "low": {"type": "number"}, "high": {"type": "number"}}}},
        "facts": {"type": "array", "items": FACT},
        "traps": {"type": "array", "items": {
            "type": "object", "required": ["kind"], "properties": {"kind": {"enum": ["result", "count"]}},
            "allOf": [{"if": {"properties": {"kind": {"const": "result"}}}, "then": RESULT},
                      {"if": {"properties": {"kind": {"const": "count"}}}, "then": COUNT}]}},
        "spec": {"type": "object", "additionalProperties": False, "properties": {
            "method": {"type": ["string", "null"]}, "by": {"type": ["string", "null"]},
            "base": {"type": ["string", "number", "null"]},
            "of": {"enum": ["subject", "paper", None]}, "near": {"type": ["string", "null"]},
            "name": {"type": ["string", "null"]}}},
    }}
# the question writer's lists are loose (a user study's system is a condition, a notebook's system a run); measures
# are not checked here because a proposal cannot declare one (a fact's measure is checked against the pack instead)
QUESTION_ENTITY_KINDS = {"methods": ("method", "condition", "run", "baseline"),
                         "baselines": ("baseline", "method", "condition", "run"), "datasets": ("dataset",)}


def check_question(q: dict[str, Any]) -> list[str]:
    probs = []
    qid = q.get("id")
    if not qid:
        return ["a question has no id"]
    if q.get("type") not in QUESTION_TYPES:
        probs.append(f"{qid}: type {q.get('type')!r} is not one of {', '.join(QUESTION_TYPES)}")
    if q.get("split") not in ("practice", "locked"):
        probs.append(f"{qid}: split {q.get('split')!r} is not practice or locked")
    if q.get("paper_type") not in PAPER_TYPES:
        probs.append(f"{qid}: paper_type {q.get('paper_type')!r} is not one of {', '.join(PAPER_TYPES)}")
    if q.get("difficulty") not in (*LEVELS, None):
        probs.append(f"{qid}: difficulty {q.get('difficulty')!r} is not D1-D4 or null")
    if q.get("papers") not in ("one", "several"):
        probs.append(f"{qid}: papers {q.get('papers')!r} is not one or several")
    if "answerable" in q and bool(q["answerable"]) == (q.get("type") in NOT_REPORTED):
        probs.append(f"{qid}: answerable {q['answerable']} does not fit type {q.get('type')}")
    if q.get("type") in NOT_REPORTED and q.get("difficulty") not in (None,):
        probs.append(f"{qid}: a not-reported question has no difficulty (it is {q['difficulty']})")
    return probs


class _Names:
    """Name -> kind for one proposal: pack names and the proposal's declared entities."""

    def __init__(self, known: Known, proposal: dict[str, Any]) -> None:
        self.known = known
        self.declared = {e["name"]: e["kind"] for e in proposal.get("entities", [])}

    def kind(self, name: str | None) -> str | None:
        if name is None:
            return None
        return self.declared.get(name) or self.known.kind(name)


def _new_name_errors(name: str, kind: str, known: Known) -> list[str]:
    n = norm(name)
    errs = []
    for real, e in known.names.items():
        r = norm(real)
        if n == r:
            return [f"entity {name!r} is already a known {e['kind']} name: use it without declaring it"]
        if len(n) >= 4 and len(r) >= 4 and fuzz.ratio(n, r) >= 90:
            errs.append(f"entity {name!r} is too close to the real name {real!r}: invent a clearly different name")
            break
    for real, pat in known.patterns:
        if pat.search(name):
            errs.append(f"entity {name!r} matches the real name {real!r}: invent a clearly different name")
            break
    if kind == "measure":
        errs.append(f"entity {name!r}: measures are never invented; use a known measure")
    return errs


def _range_errors(r: dict[str, Any]) -> list[str]:
    lo, hi = measure_bounds(r["measure"])
    where = f"range {r['dataset']} x {r['measure']}"
    if not lo <= r["low"] < r["high"] <= hi:
        return [f"{where}: needs {lo} <= low < high <= {hi}, has low {r['low']} high {r['high']}"]
    span, width = hi - lo, r["high"] - r["low"]
    if width < 0.05 * span:
        return [f"{where}: width {width:g} is below {0.05 * span:g} (5% of the measure's span); widen it"]
    if width > 0.5 * span:
        return [f"{where}: width {width:g} is above {0.5 * span:g} (half the measure's span); narrow it"]
    return []


def _same(fs: list[dict[str, Any]], keys: tuple[str, ...]) -> bool:
    return len({tuple(json.dumps(f.get(k) or {}, sort_keys=True) if k == "setting" else f.get(k) for k in keys)
                for f in fs}) <= 1


def _setting_diff(a: dict[str, Any], b: dict[str, Any]) -> set[str]:
    sa, sb = a.get("setting") or {}, b.get("setting") or {}
    return {k for k in set(sa) | set(sb) if sa.get(k) != sb.get(k)}


def check(p: dict[str, Any], q: dict[str, Any], known: Known) -> list[str]:
    v = jsonschema.Draft202012Validator(PROPOSAL_SCHEMA)
    errs = [f"{'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}"
            for e in sorted(v.iter_errors(p), key=lambda e: list(map(str, e.absolute_path)))]
    if errs:
        return errs[:20]
    qid = q["id"]
    if p["question"] != qid:
        errs.append(f"question is {p['question']!r}, expected {qid!r}")
    names = _Names(known, p)
    # declared entities
    seen = set()
    for e in p["entities"]:
        if norm(e["name"]) in seen:
            errs.append(f"entity {e['name']!r} is declared twice")
        seen.add(norm(e["name"]))
        errs += _new_name_errors(e["name"], e["kind"], known)
    for key, kinds in QUESTION_ENTITY_KINDS.items():
        if key == "baselines":     # one kind per name across questions: a listed baseline is declared a baseline
            kinds = ("condition",) if q.get("paper_type") == "user_study" else ("baseline",)
        for n in (q.get("entities") or {}).get(key) or []:
            if names.kind(n) is None:
                errs.append(f"the question names {n!r} ({key}); declare it in entities")
            elif names.kind(n) not in kinds:
                errs.append(f"the question lists {n!r} under {key}, so declare it as a {' or a '.join(kinds)}, "
                            f"not a {names.kind(n)}")
    # papers
    slots = {}
    for s in p["papers"]:
        if s["slot"] in slots:
            errs.append(f"paper slot {s['slot']} is listed twice")
        slots[s["slot"]] = s["type"]
    if p["papers"] and p["papers"][0]["type"] != q.get("paper_type"):
        errs.append(f"the first paper slot is a {p['papers'][0]['type']} paper; the question's paper_type is "
                    f"{q.get('paper_type')}")
    facts, traps = p["facts"], p["traps"]
    allf = facts + traps
    by_slot: dict[str, dict[str, Any]] = {}
    for f in allf:
        if f["slot"] in by_slot:
            errs.append(f"fact slot {f['slot']} is used twice")
        by_slot[f["slot"]] = f
    # ranges
    pr: dict[tuple[str, str], dict[str, Any]] = {}
    for r in p["ranges"]:
        if names.kind(r["dataset"]) != "dataset":
            errs.append(f"range {r['dataset']} x {r['measure']}: {r['dataset']!r} is not a known or declared dataset")
        if names.kind(r["measure"]) != "measure":
            errs.append(f"range {r['dataset']} x {r['measure']}: {r['measure']!r} is not a known measure")
        errs += _range_errors(r)
        pr[(r["dataset"], r["measure"])] = r
    # each fact
    for f in allf:
        s = f["slot"]
        role = f.get("role", "evidence")
        ptype = slots.get(f.get("paper") or "")
        if f["kind"] != "not_reported" and ptype is None:
            errs.append(f"{s}: paper {f.get('paper')!r} is not a paper slot")
        if f["kind"] in ("result", "not_reported"):
            if names.kind(f["about"]) != f["about_kind"]:
                errs.append(f"{s}: about {f['about']!r} is a {names.kind(f['about']) or 'unknown name'}, not a "
                            f"{f['about_kind']} (declare new names in entities)")
            if names.kind(f["dataset"]) != "dataset":
                errs.append(f"{s}: dataset {f['dataset']!r} is not a known or declared dataset")
            if names.kind(f["measure"]) != "measure":
                errs.append(f"{s}: measure {f['measure']!r} is not a known measure")
            if f["kind"] == "result" and ptype and f["about_kind"] not in ABOUT_BY_PAPER[ptype]:
                errs.append(f"{s}: in a {ptype} paper `about` is a {' or '.join(ABOUT_BY_PAPER[ptype])}, "
                            f"not a {f['about_kind']}")
            if f["kind"] == "result" and (f["dataset"], f["measure"]) not in known.ranges \
                    and (f["dataset"], f["measure"]) not in pr and f["measure"] not in STUDY_MEASURES:
                errs.append(f"{s}: {f['dataset']} x {f['measure']} has no range; add one to ranges")
        if f["kind"] == "count":
            if f["field"] not in COUNT_FIELDS[f["group"]]:
                errs.append(f"{s}: field {f['field']!r} is not a {f['group']} count field "
                            f"({', '.join(COUNT_FIELDS[f['group']])})")
            if ptype and ptype != COUNT_PAPER[f["group"]]:
                errs.append(f"{s}: {f['group']} counts sit in a {COUNT_PAPER[f['group']]} paper, not a {ptype} paper")
            if f["group"] == "collection" and names.kind(f.get("of")) != "dataset":
                errs.append(f"{s}: a collection count needs `of` = a known or declared dataset")
            if f["field"] == "group_size" and "group" not in (f.get("setting") or {}):
                errs.append(f"{s}: group_size needs setting.group")
            if f["field"] == "rank":
                runs = [g for g in allf if g["kind"] == "result" and g["about"] == f.get("of")
                        and g["paper"] == f["paper"]]
                if names.kind(f.get("of")) not in ("run", "baseline") or not runs:
                    errs.append(f"{s}: a rank is computed from a result: add a result fact (kind result, about "
                                f"{f.get('of')!r}, paper {f['paper']!r}, the task's dataset and measure; a trap "
                                "result is fine) for every run or organiser baseline you rank")
        if f["kind"] == "test":
            a, b = (by_slot.get(x) for x in f["between"])
            if not a or not b or a["kind"] != "result" or b["kind"] != "result":
                errs.append(f"{s}: between must name two result slots")
            elif not (a["paper"] == b["paper"] == f["paper"] and _same([a, b], ("dataset", "measure"))
                      and len(_setting_diff(a, b)) <= 1):
                errs.append(f"{s}: a test compares two results of its own paper with the same dataset and measure "
                            "(settings differ in at most one key)")
            if names.kind(f["test"]) != "test":
                errs.append(f"{s}: test {f['test']!r} is not a known test")
        if role == "evidence" and f["kind"] in ("result", "count", "test"):
            lvl = f.get("difficulty")
            if lvl not in LEVELS:
                errs.append(f"{s}: an evidence fact needs difficulty D1-D4")
            if f.get("aliases") and lvl == "D1":
                errs.append(f"{s}: aliases are only for D2-D4 facts")
            if lvl == "D4":
                r = by_slot.get(f.get("relative_to") or "")
                if f["kind"] != "result" or not r or r is f or r["kind"] != "result" or r["paper"] != f["paper"] \
                        or not _same([f, r], ("dataset", "measure")):
                    errs.append(f"{s}: a D4 result needs relative_to = another result slot of the same paper, "
                                "dataset and measure")
        if role == "distractor" and not f.get("differs_in"):
            errs.append(f"{s}: a distractor needs differs_in")
        if role == "prior" and f.get("quotes"):
            src = by_slot.get(f["quotes"])
            if not src or src["kind"] != "result" or src["paper"] == f["paper"] \
                    or not _same([src, f], ("about", "dataset", "measure")):
                errs.append(f"{s}: a prior quotes a result slot of another paper with the same about, dataset and "
                            "measure")
        if f in traps and role not in ("distractor", "prior"):
            errs.append(f"{s}: a trap has role distractor or prior")
    errs += _type_errors(p, q, by_slot)
    if q.get("difficulty") in LEVELS:
        lv = [f["difficulty"] for f in facts if f["kind"] != "not_reported" and f.get("difficulty") in LEVELS]
        if lv and max(lv) != q["difficulty"]:
            errs.append(f"the question is {q['difficulty']}; its hardest fact is {max(lv)}")
    return errs


def _type_errors(p: dict[str, Any], q: dict[str, Any], by_slot: dict[str, dict[str, Any]]) -> list[str]:
    qt, spec = q["type"], p["spec"]
    ev = [f for f in p["facts"] if f["kind"] != "not_reported"]
    nr = [f for f in p["facts"] if f["kind"] == "not_reported"]
    res = [f for f in ev if f["kind"] == "result"]
    errs = []
    if qt in NOT_REPORTED:
        if ev or len(nr) != 1:
            errs.append(f"a {qt} question has exactly one not_reported fact and no evidence facts")
        near = by_slot.get(spec.get("near") or "")
        if not near or near.get("role") != "distractor":
            errs.append(f"a {qt} question needs spec.near = the slot of a distractor trap")
        for n in nr:
            need = n.get("setting") or {}
            hit = [t["slot"] for t in p["traps"] if t["kind"] == "result"
                   and (t["about"], t["dataset"], t["measure"]) == (n["about"], n["dataset"], n["measure"])
                   and all((t.get("setting") or {}).get(k) == v for k, v in need.items())]
            if hit:
                errs.append(f"{n['slot']}: traps {hit} report the pair that is not_reported")
        if qt == "out_of_scope" and not spec.get("name"):
            errs.append("an out_of_scope question needs spec.name (what no paper covers)")
        return errs
    if nr:
        errs.append(f"a {qt} question has no not_reported fact")
    if not ev:
        return errs + [f"a {qt} question needs evidence facts"]
    papers = {f["paper"] for f in ev}
    if q.get("papers") == "one" and len(papers) != 1:
        errs.append(f"papers is one, but the evidence facts sit in {len(papers)} paper slots")
    if q.get("papers") == "several" and len(papers) < 2:
        errs.append("papers is several, but all evidence facts sit in one paper slot")
    if qt == "lookup":
        if len(ev) != 1 or ev[0]["kind"] not in ("result", "count"):
            errs.append("a lookup needs exactly one evidence fact, a result or a count")
    elif qt == "effect":
        m = spec.get("method")
        if not m:
            errs.append("an effect question needs spec.method")
        by, base = spec.get("by"), spec.get("base")
        if by and base is None:
            errs.append("effect of a setting: spec.base (the reference value of spec.by) is missing")
        for pp in sorted(papers):
            rs = [f for f in res if f["paper"] == pp]
            mine = [f for f in rs if f["about"] == m]
            if by:
                if len(rs) != 2 or len(mine) != 2:
                    errs.append(f"effect of {by}: paper {pp} needs two results of {m!r}")
                elif not _same(rs, ("dataset", "measure")) or _setting_diff(*rs) != {by}:
                    errs.append(f"effect of {by}: the two results in paper {pp} need the same dataset and measure "
                                f"and settings that differ only in {by!r}")
                elif sum(str((f.get("setting") or {}).get(by)) == str(base) for f in rs) != 1:
                    errs.append(f"effect of {by}: exactly one result in paper {pp} has {by} = {base!r} (spec.base)")
            elif len(rs) != 2 or len(mine) != 1:
                errs.append(f"effect: paper {pp} needs one result of {m!r} and one of a comparator")
            elif not _same(rs, ("dataset", "measure", "setting")):
                errs.append(f"effect: the two results in paper {pp} need the same dataset, measure and setting")
        if not _same(res, ("dataset", "measure")):
            errs.append("effect: all results need the same dataset and measure")
        if any(f["kind"] == "count" for f in ev):
            errs.append("effect: count facts do not belong to an effect question")
    elif qt == "best":
        if len(res) < 2 or len(res) != len(ev):
            errs.append("a best question needs 2+ result facts and nothing else")
        elif not _same(res, ("dataset", "measure")) or len({f["about"] for f in res}) != len(res) \
                or (len(papers) == 1 and not _same(res, ("setting",))):
            errs.append("best: the competitors need different about and the same dataset and measure (and, in one "
                        "paper, the same setting)")
        if q.get("papers") == "one" and len(papers) != 1:
            errs.append("best: the competitors sit in one paper")
    elif qt == "trend":
        by = spec.get("by")
        if not by:
            errs.append("a trend question needs spec.by (the setting that changes)")
        elif len(res) < 3 or len(res) != len(ev):
            errs.append("a trend needs 3+ result facts and nothing else")
        else:
            vals = [(f.get("setting") or {}).get(by) for f in res]
            if any(not isinstance(x, (int, float)) or isinstance(x, bool) for x in vals) or len(set(vals)) != len(vals):
                errs.append(f"trend: every point needs a different number in setting.{by}")
            rest = [{k: v for k, v in (f.get("setting") or {}).items() if k != by} for f in res]
            if not _same(res, ("about", "dataset", "measure")) or len({repr(sorted(r.items())) for r in rest}) > 1:
                errs.append(f"trend: the points differ only in setting.{by} (same about, dataset, measure)")
    elif qt == "list":
        if len(ev) < 2:
            errs.append("a list question needs 2+ facts")
        if spec.get("of") not in ("subject", "paper"):
            errs.append("a list question needs spec.of: subject or paper")
    elif qt == "conflict":
        if len(res) < 2 or len(res) != len(ev):
            errs.append("a conflict needs 2+ result facts and nothing else")
        elif not _same(res, ("about", "dataset", "measure")):
            errs.append("conflict: the results need the same about, dataset and measure")
        if len(papers) < 2:
            errs.append("conflict: the results sit in 2+ different paper slots")
    return errs


def plan_question(q: dict[str, Any], known: Known, proposer: Any, max_repairs: int = 2) -> dict[str, Any]:
    """Propose, check, and repair at most `max_repairs` times with the error list. Every attempt is kept."""
    qprobs = check_question(q)
    if qprobs:
        return {"question": q["id"], "ok": False, "proposal": None, "errors": qprobs, "attempts": [],
                "question_problems": True}
    attempts: list[dict[str, Any]] = []
    errors: list[str] | None = None
    prev: Any = None
    for _ in range(1 + max_repairs):
        prop, rec = proposer.propose(q, known, errors, prev)
        errs = check(prop, q, known) if prop is not None else [rec.get("reason") or "no reply"]
        attempts.append({"call": rec, "proposal": prop, "errors": errs})
        if not errs:
            return {"question": q["id"], "ok": True, "proposal": prop, "errors": [], "attempts": attempts}
        errors, prev = errs, prop
    return {"question": q["id"], "ok": False, "proposal": None, "errors": errors or [], "attempts": attempts}
