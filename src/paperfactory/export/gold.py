"""Gold answers recomputed from the world's facts, by code only (contract.md, "Export").

    answer_for(question, world) -> (answer dict, problems)

A question (questions input, see __init__) names its type, its fact ids and, where the type needs it, a `spec`:
  lookup        facts: one result, collection or count fact         -> {value, unit, measure, dataset, about}
                (a count: measure = its field, dataset = about = its `of`)
  effect        spec.method (entity id); facts: per study one fact of the method and one of its comparator, same
                measure and dataset, and optionally a test fact between the two
                    -> {direction, significant, delta, studies, verdict, counts} (+ test, p with one test)
                per study {direction: higher|lower|equal (method vs comparator by the printed values), delta,
                significant: true|false from its test fact, null without one, test?, p?}. The answer keeps both parts
                (Aditya, 8 Dec): "slightly higher, not significant" is direction higher + significant false.
                effect of a setting on one system: spec.by (setting name) and spec.base (its reference value); per
                study two facts of spec.method whose settings differ only in `by`, one at `base`; delta = the other
                minus the base one, same verdict rule                -> + differs_in: [by], studies[].setting
  best          facts: results of one measure and dataset           -> {winner, value, runner_up}
  trend         spec.by (setting name); facts: one per setting value -> {direction, points}
  list          spec.of "subject" (default) or "paper"              -> {entities}
  conflict      facts: results of one setting in 2+ papers          -> {values: [{paper, value}]}
                (+ differs_in: the setting names whose values differ between the facts, when any)
  absent, out_of_scope                                              -> {not_reported: true}
  near_miss     spec.near (fact id, a real lookalike)               -> {not_reported: true, near}
Rules (code, so a gold value never depends on a model):
  - numbers are Decimal, printed with the fact's `decimals`, rounded half up; JSON carries them as numbers.
  - a fact's subject is about["method"], else about["baseline"], else its one about value that is not the dataset;
    its dataset is fact["dataset"], else about["dataset"]. Ids are entity ids (names live in world.json).
  - direction of a measure: entity field `higher_is_better` (default true).
  - effect, per study: delta = method - comparator at the facts' precision; direction higher (delta > 0), lower
    (< 0) or equal. The question's direction is the most common study direction (a tie is a problem: change the
    question); significant is the studies' common value (studies that disagree are a problem); delta is the plain
    mean of the study deltas. Convenience only (scoring uses direction and significant): verdict per study is
    "no_difference" when |delta| <= spec.margin, or without a margin <= the larger of the two spreads, else
    improves/worsens by the measure's direction; the question's verdict is the most common one; counts = studies
    per verdict.
  - best: a tie for first place is a problem. trend: points sorted by the setting value; "up"/"down" when every step
    rises/falls by more than spec.margin (default 0), "flat" when no step moves more than it; anything else is a
    problem (the question is not a trend).
"""
from __future__ import annotations

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

NOT_REPORTED = ("absent", "near_miss", "out_of_scope")
ANSWERABLE = ("lookup", "effect", "best", "trend", "list", "conflict")
TYPES = (*ANSWERABLE, *NOT_REPORTED)


def dec(x: Any) -> Decimal:
    return Decimal(str(x))


def rounded(x: Decimal, decimals: int | None) -> Decimal:
    return x if decimals is None else x.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def num(x: Decimal) -> int | float:
    """A Decimal as a JSON number (int when it has no fraction)."""
    return int(x) if x == x.to_integral_value() and x.as_tuple().exponent >= 0 else float(x)


def facts_by_id(world: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["id"]: f for f in world.get("facts", [])}


def paper_of(f: dict[str, Any], world: dict[str, Any]) -> str | None:
    if f.get("paper"):
        return f["paper"]
    st = world.get("studies", {}).get(f.get("study") or "")
    return st["paper"] if st else None


def dataset_of(f: dict[str, Any]) -> str | None:
    if f.get("kind") == "count":
        return f.get("of")
    return f.get("dataset") or (f.get("about") or {}).get("dataset") or (
        f.get("entity") if f.get("kind") == "collection" else None)


def subject_of(f: dict[str, Any]) -> str | None:
    about = f.get("about") or {}
    if isinstance(about, str):
        return about
    for k in ("method", "baseline"):
        if about.get(k):
            return about[k]
    rest = [v for k, v in about.items() if k != "dataset"]
    return rest[0] if len(rest) == 1 else None


def higher_is_better(world: dict[str, Any], measure: str) -> bool:
    e = world.get("entities", {}).get(measure) or {}
    return bool((e.get("fields") or {}).get("higher_is_better", True))


def value_of(f: dict[str, Any]) -> Decimal:
    return rounded(dec(f["value"]), f.get("decimals"))


def _results(q: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> list[dict[str, Any]]:
    out = []
    for fid in q.get("facts", []):
        f = facts.get(fid)
        if f is None:
            probs.append(f"{q['id']}: fact {fid} is not in the world")
        elif f.get("kind") != "result":
            probs.append(f"{q['id']}: fact {fid} is a {f.get('kind')} fact, a {q['type']} question needs results")
        else:
            out.append(f)
    return out


def _same(rs: list[dict[str, Any]], key: str, get: Any, q: dict[str, Any], probs: list[str]) -> None:
    got = {get(f) for f in rs}
    if len(got) > 1:
        probs.append(f"{q['id']}: its facts differ in {key} ({', '.join(sorted(map(str, got)))})")


def lookup(q: dict[str, Any], world: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> dict:
    if len(q.get("facts", [])) != 1:
        probs.append(f"{q['id']}: a lookup needs exactly one fact, it has {len(q.get('facts', []))}")
        return {}
    f = facts.get(q["facts"][0])
    if f is None:
        probs.append(f"{q['id']}: fact {q['facts'][0]} is not in the world")
        return {}
    if f.get("kind") == "collection":
        return {"value": num(value_of(f)), "unit": f.get("unit") or "", "measure": f["field"],
                "dataset": f["entity"], "about": f["entity"]}
    if f.get("kind") == "count":
        return {"value": num(value_of(f)), "unit": f.get("unit") or "", "measure": f["field"],
                "dataset": f.get("of"), "about": f.get("of")}
    if f.get("kind") != "result":
        probs.append(f"{q['id']}: fact {f['id']} is a {f.get('kind')} fact; a lookup needs a result or collection")
        return {}
    return {"value": num(value_of(f)), "unit": f.get("unit") or "", "measure": f["measure"],
            "dataset": dataset_of(f), "about": subject_of(f)}


def effect(q: dict[str, Any], world: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> dict:
    spec = q.get("spec") or {}
    method = spec.get("method")
    if not method:
        probs.append(f"{q['id']}: an effect question needs spec.method (the entity id whose effect is asked)")
        return {}
    tests = [facts[x] for x in q.get("facts", []) if facts.get(x, {}).get("kind") == "test"]
    rs = _results(dict(q, facts=[x for x in q.get("facts", []) if facts.get(x, {}).get("kind") != "test"]),
                  facts, probs)
    _same(rs, "measure", lambda f: f["measure"], q, probs)
    _same(rs, "dataset", dataset_of, q, probs)
    by_study: dict[str, list[dict[str, Any]]] = {}
    for f in rs:
        by_study.setdefault(f["study"], []).append(f)
    studies = []
    by = spec.get("by")
    for sid, fs in by_study.items():
        if by:
            pair = _setting_pair(q, sid, fs, method, by, spec.get("base"), probs)
            if pair is None:
                continue
            mine, other = [pair[0]], [pair[1]]
        else:
            mine = [f for f in fs if subject_of(f) == method]
            other = [f for f in fs if subject_of(f) != method]
        if len(fs) != 2 or len(mine) != 1 or len(other) != 1:
            probs.append(f"{q['id']}: study {sid} needs one fact of {method} and one of its comparator, "
                         f"it has {[f['id'] for f in fs]}")
            continue
        a, b = mine[0], other[0]
        d = max(a.get("decimals") or 0, b.get("decimals") or 0)
        delta = rounded(value_of(a) - value_of(b), d)
        margin = dec(spec["margin"]) if spec.get("margin") is not None else \
            max(dec(a.get("spread") or 0), dec(b.get("spread") or 0))
        up = higher_is_better(world, a["measure"])
        if abs(delta) <= margin:
            verdict = "no_difference"
        else:
            verdict = "improves" if (delta > 0) == up else "worsens"
        direction = "higher" if delta > 0 else "lower" if delta < 0 else "equal"
        studies.append({"study": sid, "paper": paper_of(a, world), "method_fact": a["id"], "comparator_fact": b["id"],
                        "comparator": subject_of(b), "delta": num(delta), "direction": direction,
                        "significant": None, "verdict": verdict, "_d": d, "_delta": delta})
        if by:
            studies[-1]["setting"] = {by: [(b.get("setting") or {}).get(by), (a.get("setting") or {}).get(by)]}
    if not studies:
        if not any("study" in p for p in probs):
            probs.append(f"{q['id']}: no study to compare")
        return {}
    for t in tests:      # a test between a study's two facts gives that study's significance (and p)
        hit = [s for s in studies if {s["method_fact"], s["comparator_fact"]} == set(t.get("between") or [])]
        if not hit:
            probs.append(f"{q['id']}: test {t['id']} is not between the two facts of one study")
        for s in hit:
            s["significant"] = bool(t.get("significant"))
            s["test"] = t.get("test")
            if t.get("p") is not None:
                s["p"] = t["p"]
    dirs = Counter(s["direction"] for s in studies).most_common()
    if len(dirs) > 1 and dirs[0][1] == dirs[1][1]:
        probs.append(f"{q['id']}: the study directions tie ({dict(dirs)}); change the question or its studies")
    sig = {s["significant"] for s in studies}
    if len(sig) > 1:
        probs.append(f"{q['id']}: the studies disagree on significance ({sorted(map(str, sig))})")
    counts = Counter(s["verdict"] for s in studies)
    top = counts.most_common()
    d = max(s["_d"] for s in studies)
    mean = rounded(sum((s["_delta"] for s in studies), Decimal(0)) / len(studies), d)
    for s in studies:
        del s["_d"], s["_delta"]
    out = {"direction": dirs[0][0], "significant": next(iter(sig)) if len(sig) == 1 else None,
           "delta": num(mean), "verdict": top[0][0],
           "counts": {k: counts.get(k, 0) for k in ("improves", "worsens", "no_difference")},
           "studies": sorted(studies, key=lambda s: (s["paper"] or "", s["study"]))}
    if by:
        out["differs_in"] = [by]
    if len(tests) == 1:
        out["test"] = tests[0].get("test")
        if tests[0].get("p") is not None:
            out["p"] = tests[0]["p"]
    return out


def _setting_pair(q: dict[str, Any], sid: str, fs: list[dict[str, Any]], method: str, by: str, base: Any,
                  probs: list[str]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(treated fact, base fact) of one study for an effect of setting `by`; None (with a problem) otherwise."""
    def rest(f: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in (f.get("setting") or {}).items() if k != by}
    if len(fs) != 2 or any(subject_of(f) != method for f in fs):
        probs.append(f"{q['id']}: study {sid} needs two facts of {method} (an effect of {by}), "
                     f"it has {[f['id'] for f in fs]}")
        return None
    vals = [(f.get("setting") or {}).get(by) for f in fs]
    if rest(fs[0]) != rest(fs[1]) or vals[0] == vals[1] or None in vals:
        probs.append(f"{q['id']}: study {sid}: the two facts must differ only in setting {by!r}")
        return None
    base_f = [f for f in fs if str((f.get("setting") or {}).get(by)) == str(base)]
    if len(base_f) != 1:
        probs.append(f"{q['id']}: study {sid}: no fact has {by} = {base!r} (spec.base)")
        return None
    other = fs[1] if fs[0] is base_f[0] else fs[0]
    return other, base_f[0]


def best(q: dict[str, Any], world: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> dict:
    rs = _results(q, facts, probs)
    if len(rs) < 2:
        probs.append(f"{q['id']}: a best question needs 2+ results")
        return {}
    _same(rs, "measure", lambda f: f["measure"], q, probs)
    _same(rs, "dataset", dataset_of, q, probs)
    up = higher_is_better(world, rs[0]["measure"])
    ranked = sorted(rs, key=lambda f: value_of(f), reverse=up)
    if value_of(ranked[0]) == value_of(ranked[1]):
        probs.append(f"{q['id']}: first place is a tie ({ranked[0]['id']}, {ranked[1]['id']})")
    return {"winner": subject_of(ranked[0]), "value": num(value_of(ranked[0])), "runner_up": subject_of(ranked[1]),
            "winner_fact": ranked[0]["id"]}


def trend(q: dict[str, Any], world: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> dict:
    by = (q.get("spec") or {}).get("by")
    if not by:
        probs.append(f"{q['id']}: a trend question needs spec.by (the setting the values change with)")
        return {}
    rs = _results(q, facts, probs)
    for key, get in (("subject", subject_of), ("measure", lambda f: f["measure"]), ("dataset", dataset_of)):
        _same(rs, key, get, q, probs)
    missing = [f["id"] for f in rs if by not in (f.get("setting") or {})]
    if missing or len(rs) < 2:
        probs.append(f"{q['id']}: a trend needs 2+ results with setting {by!r} (missing on {missing})")
        return {}
    pts = sorted(((dec(f["setting"][by]), value_of(f)) for f in rs), key=lambda p: p[0])
    if len({p[0] for p in pts}) < len(pts):
        probs.append(f"{q['id']}: two results share the same {by}")
    margin = dec((q.get("spec") or {}).get("margin") or 0)
    steps = [b[1] - a[1] for a, b in zip(pts, pts[1:])]
    if all(s > margin for s in steps):
        direction = "up"
    elif all(s < -margin for s in steps):
        direction = "down"
    elif all(abs(s) <= margin for s in steps):
        direction = "flat"
    else:
        probs.append(f"{q['id']}: the values do not move one way ({[str(s) for s in steps]}); not a trend")
        direction = "mixed"
    return {"direction": direction, "points": [[num(x), num(v)] for x, v in pts], "by": by}


def list_(q: dict[str, Any], world: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> dict:
    of = (q.get("spec") or {}).get("of", "subject")
    out = set()
    for fid in q.get("facts", []):
        f = facts.get(fid)
        if f is None:
            probs.append(f"{q['id']}: fact {fid} is not in the world")
            continue
        got = paper_of(f, world) if of == "paper" else subject_of(f)
        if got is None:
            probs.append(f"{q['id']}: fact {fid} has no {of}")
        else:
            out.add(got)
    return {"entities": sorted(out), "of": of}


def conflict(q: dict[str, Any], world: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> dict:
    rs = _results(q, facts, probs)
    _same(rs, "measure", lambda f: f["measure"], q, probs)
    _same(rs, "dataset", dataset_of, q, probs)
    vals = sorted(({"paper": paper_of(f, world), "value": num(value_of(f)), "fact": f["id"]} for f in rs),
                  key=lambda v: (v["paper"] or "", v["fact"]))
    if len({v["value"] for v in vals}) < 2:
        probs.append(f"{q['id']}: a conflict needs 2+ different values")
    keys = sorted({k for f in rs for k in (f.get("setting") or {})})
    differs = [k for k in keys if len({repr((f.get("setting") or {}).get(k)) for f in rs}) > 1]
    return {"values": vals, "differs_in": differs} if differs else {"values": vals}


def not_reported(q: dict[str, Any], world: dict[str, Any], facts: dict[str, dict[str, Any]], probs: list[str]) -> dict:
    out: dict[str, Any] = {"not_reported": True}
    if q["type"] == "near_miss":
        near = (q.get("spec") or {}).get("near")
        if not near or near not in facts:
            probs.append(f"{q['id']}: a near_miss question needs spec.near, a fact id in the world")
        else:
            out["near"] = near
    if q["type"] == "absent" and not any(facts.get(f, {}).get("role") == "not_reported" for f in q.get("facts", [])):
        probs.append(f"{q['id']}: an absent question needs its not_reported fact in facts")
    return out


MAKERS = {"lookup": lookup, "effect": effect, "best": best, "trend": trend, "list": list_, "conflict": conflict,
          "absent": not_reported, "near_miss": not_reported, "out_of_scope": not_reported}


def answer_for(q: dict[str, Any], world: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    probs: list[str] = []
    if q.get("type") not in MAKERS:
        return {}, [f"{q.get('id')}: type {q.get('type')!r} is not one of {', '.join(TYPES)}"]
    return MAKERS[q["type"]](q, world, facts_by_id(world), probs), probs


def same_answer(a: Any, b: Any) -> bool:
    """Two gold answers agree: numbers compared as Decimals (0.50 == 0.5), lists in order, dicts by keys."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return dec(a) == dec(b)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_answer(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same_answer(x, y) for x, y in zip(a, b))
    return a == b
