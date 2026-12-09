"""Questions written by someone else, answer key still by code.

    python -m paperfactory.grow check-authored --seed-dir data/seed/webis100 --file questions.authored.jsonl [--out DIR --name test]

An author (a person, or an agent that has never seen the QA system) writes questions in plain language and, for
each, a small `gold` rule over the fact table. Code evaluates the rule; the author never types an answer. A rule
that matches nothing, or more than it should, is reported with the matching facts so the author can tighten it.

One JSON object per line:
  {"qid": "t01", "type": "lookup|effect|best|trend|list", "question": "...", "note": "what makes it hard",
   "scope_papers": ["P43"],            optional: only when the question itself names the paper(s)
   "scope_table": "P43/T2",            optional: only when the question itself names the table
   "gold": {...}}

A filter picks facts (one printed number each) from facts.jsonl. Keys, all optional, all must hold:
  paper, table ("P43/T2"), about (the system, run, interface or thing), measure, on (test set or campaign),
  kind ("result" | "stat" | "setup" | "delta"), setting (the fact's setting must equal this object),
  setting_has (the fact's setting must contain these pairs), run_of ("" = not a re-run, "P44" = re-run in P44).

gold rules by type:
  lookup  {"op": "lookup", "fact": FILTER}                      exactly one distinct value (the same value printed twice is fine)
          {"op": "lookup", "fact": FILTER, "part": "spread"}    the number after ±; "low"/"high": the ends of [low, high]
          {"op": "lookup", "fact": FILTER, "expect": "several"} two or more distinct values; the answer is all of them
          {"op": "lookup", "fact": FILTER, "expect": "several", "default": FILTER}
                                                                 the question leaves a setting open: right is every value, or
                                                                 the `default` one (the paper's plain setting) with a note
                                                                 that another exists
          {"op": "lookup", "fact": FILTER, "expect": "absent", "reason": "not_reported"}
                                                                 no printed fact matches: the right answer is "nothing";
                                                                 reason: not_reported | not_found | only_in_figure | other_measure_only
  effect  {"op": "effect", "a": FILTER, "b": FILTER}            a - b; each side exactly one distinct value
  best    {"op": "best", "pool": FILTER, "direction": "max", "position": 1}
                                                                 every candidate (`about`) of the pool has one value; no tie at the position
  trend   {"op": "trend", "series": FILTER, "by": "depth"}      three or more facts that differ in setting[by]; code orders them and names the direction
  list    {"op": "list", "pool": FILTER, "bound": {"op": ">=", "number": "0.50"}}   the candidates that pass (no bound: all candidates)
"""
from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path
from typing import Any

from paperfactory.grow.questions import direction

TYPES = ("lookup", "effect", "best", "trend", "list")
KEYS = {"paper", "table", "about", "measure", "on", "kind", "setting", "setting_has", "run_of"}
KEEP = ("paper", "about", "measure", "on", "setting", "value", "shown", "spans", "where")


def pick(facts: list[dict], flt: Any, printed: bool = True) -> list[dict] | str:
    if not isinstance(flt, dict) or not flt:
        return "a filter is a non-empty object"
    bad = set(flt) - KEYS
    if bad:
        return f"unknown filter keys: {', '.join(sorted(bad))} (allowed: {', '.join(sorted(KEYS))})"
    out = []
    for f in facts:
        if f["printed"] != printed:
            continue
        if any(k in flt and f[k] != flt[k] for k in ("paper", "about", "measure", "on", "kind", "run_of")):
            continue
        if "table" in flt and f["where"].get("table") != flt["table"]:
            continue
        if "setting" in flt and f["setting"] != flt["setting"]:
            continue
        if "setting_has" in flt and any(f["setting"].get(k) != v for k, v in flt["setting_has"].items()):
            continue
        out.append(f)
    return out


def show(fs: list[dict], n: int = 6) -> str:
    return "; ".join(f"{f['id']} {f['paper']} {f['about']} | {f['measure']} | on {f['on'] or '-'} | {json.dumps(f['setting'])} "
                     f"= {f['value']} ({f['where'].get('table') or ('prose' if f['where'].get('slot') else 'figure')})" for f in fs[:n]) \
        + (f" ... +{len(fs) - n} more" if len(fs) > n else "")


def one_value(fs: list[dict], what: str) -> str | None:
    if not fs:
        return f"{what}: no printed fact matches"
    if len({f["value"] for f in fs}) > 1:
        return f"{what}: {len({f['value'] for f in fs})} different values match; tighten the filter: {show(fs)}"
    return None


def per_candidate(fs: list[dict]) -> dict[str, list[dict]] | str:
    by: dict[str, list[dict]] = {}
    for f in fs:
        by.setdefault(f["about"], []).append(f)
    multi = {k: v for k, v in by.items() if len({x["value"] for x in v}) > 1}
    if multi:
        k, v = next(iter(multi.items()))
        return f"candidate {k!r} has several values in the pool; tighten the filter: {show(v)}"
    return by


def evaluate(q: dict, facts: list[dict]) -> dict | str:
    """The gold of one authored question, or a message that says what is wrong with its rule."""
    g = q.get("gold")
    if q.get("type") not in TYPES or not isinstance(g, dict) or not str(q.get("question", "")).strip():
        return f"needs type (one of {', '.join(TYPES)}), question and gold"
    op = g.get("op")
    want = {"lookup": "lookup", "effect": "effect", "best": "best", "trend": "trend", "list": "list"}[q["type"]]
    if op != want:
        return f"type {q['type']} needs gold.op {want!r}"
    out: dict[str, Any] = {"family": f"authored_{q['type']}", "type": q["type"], "tests": str(q.get("note", "")), "line": -1,
                           "question": q["question"], "derived_by": "code (paperfactory.grow.authored over facts.jsonl); question by an independent author"}
    if q.get("scope_papers") or q.get("scope_table"):
        out["scope"] = {"papers": list(q.get("scope_papers") or [str(q["scope_table"]).split("/")[0]]),
                        **({"tables": [q["scope_table"]]} if q.get("scope_table") else {})}
    used: list[dict] = []
    if op == "lookup":
        fs = pick(facts, g.get("fact"))
        if isinstance(fs, str):
            return fs
        expect = g.get("expect", "one")
        if expect == "absent":
            if fs:
                return f"expect absent, but printed facts match: {show(fs)}"
            if g.get("reason") not in ("not_reported", "not_found", "only_in_figure", "other_measure_only"):
                return "expect absent needs reason: not_reported | not_found | only_in_figure | other_measure_only"
            hidden = pick(facts, g.get("fact"), printed=False)
            if g["reason"] == "only_in_figure" and not hidden:
                return "only_in_figure: no fact that a figure shows matches this filter"
            out.update(kind="abstain", reason=g["reason"], answer_facts=[], pool_facts=[])
        elif expect == "several":
            if len({f["value"] for f in fs}) < 2:
                return f"expect several, but {len({f['value'] for f in fs})} distinct value(s) match: {show(fs)}"
            out.update(kind="values", answer=sorted({f["value"] for f in fs}), answer_facts=[f["id"] for f in fs])
            if g.get("default"):                  # the plain reading of a question that leaves the setting open
                d = pick(facts, g["default"])
                if isinstance(d, str):
                    return d
                if len({f["value"] for f in d}) != 1 or not {f["id"] for f in d} <= {f["id"] for f in fs}:
                    return f"default must pick one distinct value among the matched facts; it picks: {show(d) or 'nothing'}"
                out["default"] = d[0]["value"]
            used = fs
        else:
            err = one_value(fs, "fact")
            if err:
                return err
            part = g.get("part", "value")
            if part == "value":
                ans = fs[0]["value"]
            elif part == "spread" and fs[0]["extra"].get("sd") is not None:
                ans = str(fs[0]["extra"]["sd"])
            elif part in ("low", "high") and fs[0]["extra"].get("ci"):
                ans = str(fs[0]["extra"]["ci"][0 if part == "low" else 1])
            else:
                return f"part {part!r}: this fact has no such part (extra: {fs[0]['extra']})"
            out.update(kind="value", answer=ans, answer_facts=[fs[0]["id"]], alternatives=[[f["id"]] for f in fs])
            used = fs
    elif op == "effect":
        a, b = pick(facts, g.get("a")), pick(facts, g.get("b"))
        if isinstance(a, str) or isinstance(b, str):
            return a if isinstance(a, str) else b
        err = one_value(a, "a") or one_value(b, "b")
        if err:
            return err
        places = max(len(x["value"].split(".")[1]) if "." in x["value"] else 0 for x in (a[0], b[0]))
        out.update(kind="value", answer=f"{abs(float(a[0]['value']) - float(b[0]['value'])):.{places}f}", abs_ok=True,
                   answer_facts=[a[0]["id"], b[0]["id"]], alternatives=[[x["id"], y["id"]] for x, y in itertools.islice(itertools.product(a, b), 12)])
        used = a + b
    elif op in ("best", "list"):
        fs = pick(facts, g.get("pool"))
        if isinstance(fs, str):
            return fs
        by = per_candidate(fs)
        if isinstance(by, str):
            return by
        if len(by) < 2:
            return f"the pool has {len(by)} candidate(s); a ranking or a list needs two or more: {show(fs)}"
        cands = sorted(((float(v[0]["value"]), k, v[0]) for k, v in by.items()), reverse=True)
        used = fs
        if op == "best":
            if g.get("direction") not in ("max", "min"):
                return 'best needs "direction": "max" or "min"'
            order = cands if g["direction"] == "max" else cands[::-1]
            pos = int(g.get("position", 1))
            if not 1 <= pos <= len(order):
                return f"position {pos} of {len(order)} candidates"
            if [x[0] for x in order].count(order[pos - 1][0]) > 1:
                return f"tie at position {pos}: {[(x[1], x[0]) for x in order[:pos + 2]]}"
            win = order[pos - 1][2]
            out.update(kind="name", answer=win["about"], value=win["value"], answer_facts=[win["id"]],
                       alternatives=[[f["id"]] for f in by[win["about"]]], pool_facts=[v[0]["id"] for v in by.values()])
        else:
            bound = g.get("bound")
            keep = cands
            if bound:
                try:
                    lim = float(str(bound["number"]).replace(",", ""))
                    test = {">=": lambda v: v >= lim, ">": lambda v: v > lim, "<=": lambda v: v <= lim, "<": lambda v: v < lim}[bound["op"]]
                except (KeyError, ValueError, TypeError):
                    return 'bound is {"op": ">=" | ">" | "<=" | "<", "number": "<as in the question>"}'
                if str(bound["number"]) not in q["question"]:
                    return f"the bound {bound['number']!r} must stand in the question text"
                if any(abs(x[0] - lim) < 1e-9 for x in cands):
                    return "a candidate sits exactly on the bound; move the bound"
                keep = [x for x in cands if test(x[0])]
                if not keep or len(keep) == len(cands):
                    return f"the bound keeps {len(keep)} of {len(cands)} candidates; pick one that splits them"
            out.update(kind="names", answer=sorted(x[1] for x in keep), answer_facts=[x[2]["id"] for x in keep],
                       pool_facts=[v[0]["id"] for v in by.values()])
    elif op == "trend":
        fs = pick(facts, g.get("series"))
        if isinstance(fs, str):
            return fs
        key = g.get("by")
        steps: dict[Any, list[dict]] = {}
        for f in fs:
            if key not in f["setting"]:
                return f"a fact of the series has no setting[{key!r}]: {show([f])}"
            steps.setdefault(f["setting"][key], []).append(f)
        if len(steps) < 3 or any(len({x["value"] for x in v}) > 1 for v in steps.values()):
            return f"a trend needs three or more steps with one value each; got {{step: values}} = { {k: sorted({x['value'] for x in v}) for k, v in steps.items()} }"
        order = sorted(steps)
        ser = [steps[k][0] for k in order]
        out.update(kind="trend", answer=direction([float(f["value"]) for f in ser]), values=[f["value"] for f in ser],
                   steps=[str(k) for k in order], answer_facts=[f["id"] for f in ser])
        used = fs
    out.setdefault("pool_facts", list(out.get("answer_facts", [])))
    hurt = [f for f in used if f["id"] in out.get("answer_facts", []) and f["where"].get("damaged")]
    if hurt and out["kind"] == "value" and all(any(x["where"].get("damaged") for x in used if x["id"] in alt) for alt in out.get("alternatives") or [out["answer_facts"]]):
        out.update(abstain_ok=True, damage={"kind": hurt[0]["where"]["damaged"]})    # the only print of the value is a broken row
    ids = set(out.get("answer_facts", [])) | set(out["pool_facts"]) | {x for alt in out.get("alternatives", []) for x in alt}
    by_id = {f["id"]: f for f in used}
    all_by = {f["id"]: f for f in facts}
    out["facts"] = {i: {k: (by_id.get(i) or all_by[i])[k] for k in KEEP} for i in sorted(ids)}
    if "scope" in out and any(f["paper"] not in out["scope"]["papers"] for f in out["facts"].values()):
        return f"the gold uses facts outside scope_papers {out['scope']['papers']}"
    return out


def check_file(seed_dir: Path, file: Path, out: Path | None = None, name: str = "test") -> int:
    facts = [json.loads(x) for x in (seed_dir / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines() if x.strip()]
    gold, bad, seen = {}, 0, set()
    for q in rows:
        qid = str(q.get("qid", "?"))
        res = "duplicate qid" if qid in seen else evaluate(q, facts)
        seen.add(qid)
        if isinstance(res, str):
            bad += 1
            print(f"PROBLEM {qid}: {res}")
        else:
            gold[qid] = res
            ans = res.get("answer", res.get("reason"))
            print(f"ok {qid} [{res['type']}/{res['kind']}] {json.dumps(ans, ensure_ascii=False)[:90]}" + (f" = {res['value']}" if res.get("value") and res["kind"] == "name" else ""))
    print(f"{len(gold)} ok, {bad} with problems; by type: { {t: sum(1 for g in gold.values() if g['type'] == t) for t in TYPES} }")
    if out is not None and not bad:
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{name}.questions.jsonl").write_text("".join(json.dumps({"qid": k, "question": g["question"]}, ensure_ascii=False) + "\n" for k, g in gold.items()), encoding="utf-8")
        text = json.dumps(gold, ensure_ascii=False, indent=1)
        (out / f"{name}.gold.json").write_text(text, encoding="utf-8")
        (out / f"{name}.gold.sha256").write_text(hashlib.sha256(text.encode()).hexdigest() + "\n", encoding="utf-8")
        print(f"written: {out}/{name}.questions.jsonl, {name}.gold.json")
    return 1 if bad else 0
