"""All questions -> checked proposals -> papers, numbers, world, gold, plans and pack additions (code only after
the proposals).

    build(questions, out, seed, proposer, known=None) -> report dict

Steps:
1. plan: each question through check.plan_question (Sonnet proposes, code checks, at most 2 repairs).
2. freeze: new names and ranges of accepted proposals are appended to `names_added.json` / `ranges_added.jsonl`
   in the output folder (each `origin: "synthetic"`). Items already there win (append-only, frozen): a later rerun
   or a later proposal cannot change a frozen name's kind or a frozen range.
3. papers: P1-P10 method, P11-P14 collection, P15-P16 comparison, P17-P18 user study, P19-P20 notebook. Each
   question's paper slots go to papers of the slot's type: locked questions first, a new method stays in the paper
   that introduced it, else the least-loaded paper; at most 3 locked and 6 questions per paper. Donor form cards:
   method/collection from donors.json (seeded order, no card twice); comparison/user_study/notebook from
   forms_synthetic.jsonl ids S-<type>-<n> when that file has them, else null (reported).
4. numbers (quant.draw, rng seeded by seed, question id and attempt): results inside their range; one value per
   (about, dataset, measure, setting, without) across the world, except a conflict question's facts and priors
   (a prior copies the value it quotes; a conflict fact whose key already has a value takes it, and the first
   conflict fact of a key gives later facts their value); trend points move one way; a question whose gold has a problem (tie, mixed
   trend, equal conflict values, D4 equal to its reference) is redrawn, up to 30 times. Counts: collection and
   campaign counts are one value per (of, field, setting) across the world; study counts per paper: kept =
   recruited - excluded, group sizes sum to kept; a campaign rank comes from a hidden leaderboard of `teams`
   values (stored on the fact as `basis`). Tests: `significant` by rule (see `significance`).
5. world.json (ir.check_world must pass), questions.jsonl (export input rows with spec), gold.jsonl
   (export.build.gold_rows, i.e. export/gold.py), plans/<P>.json, proposals/<Q>.json, report.json.

Everything written is a function of the questions, the seed, the pack and the cached replies: a rerun with the
same seed and cache writes byte-identical files (timings go to run-log.json only, which is not frozen)."""
from __future__ import annotations

import json
import math
import random
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from typing import Any

from paperfactory import ir
from paperfactory.export.build import gold_rows
from paperfactory.export.gold import answer_for, same_answer
from paperfactory.files import write_json, write_text
from paperfactory.planner import check as check_
from paperfactory.planner.context import (ALPHA, COUNT_RANGES, LEVELS, NOT_REPORTED, PACK, PAPER_COUNTS, RUNS,
                                          STUDY_MEASURES, STUDY_N, T_TESTS, Known, eid, load_known, measure_bounds,
                                          measure_decimals, measure_entity, unit_of)
from paperfactory.quant import draw

VENUE = {"method": "SIGIR", "collection": "SIGIR (resource track)", "comparison": "ECIR", "user_study": "CHIIR",
         "notebook": "CLEF Working Notes"}
MAX_LOCKED, MAX_QUESTIONS, ATTEMPTS = 3, 6, 30
SCHEMA_KINDS = {"paper": {"year": {"type": "year"}, "venue": {"type": "text"}},
                "study": {"year": {"type": "year"}, "paper": {"type": "ref", "ref": "paper"},
                          "runs": {"type": "count", "range": [1, 100]}},
                "method": {}, "baseline": {}, "dataset": {}, "encoder": {}, "test": {}, "condition": {}, "run": {},
                "measure": {"better": {"type": "choice", "choices": ["lower", "higher"]}}}


# ---------------------------------------------------------------- statistics (tests)

def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > 1e-300 else 1e-300)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > 1e-300 else 1e-300)
        c = 1 + aa / c if abs(1 + aa / c) > 1e-300 else 1e-300
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > 1e-300 else 1e-300)
        c = 1 + aa / c if abs(1 + aa / c) > 1e-300 else 1e-300
        de = d * c
        h *= de
        if abs(de - 1) < 1e-12:
            break
    return h


def _ibeta(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lb = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lb) * _betacf(a, b, x) / a
    return 1 - math.exp(lb) * _betacf(b, a, 1 - x) / b


def t_p_two_sided(t: float, df: float) -> float:
    return _ibeta(df / 2, 0.5, df / (df + t * t))


def significance(test_name: str, a: dict[str, Any], b: dict[str, Any], n: int, span: float) -> dict[str, Any]:
    """Rule: t-tests (`t-test`, `paired t-test`) -> Welch's t from the two means, their spreads (standard deviations)
    and n per side, two-sided p; significant when p < 0.05; p printed with 3 decimals. Without spreads, and for every
    other test (no p): significant when |a - b| > 2 x the larger spread, or, with no spread, > 2% of the measure's
    span."""
    va, vb = float(a["value"]), float(b["value"])
    sa, sb = float(a.get("spread") or 0), float(b.get("spread") or 0)
    if test_name in T_TESTS and (sa > 0 or sb > 0) and n >= 2:
        se2 = sa * sa / n + sb * sb / n
        t = (va - vb) / math.sqrt(se2)
        df = se2 * se2 / ((sa * sa / n) ** 2 / (n - 1) + (sb * sb / n) ** 2 / (n - 1))
        p = t_p_two_sided(t, df)
        p3 = float(Decimal(str(p)).quantize(Decimal("0.001")))
        return {"significant": p < ALPHA, "p": max(p3, 0.001), "n": n, "rule": "welch_t"}
    bar = 2 * max(sa, sb) if max(sa, sb) > 0 else 0.02 * span
    return {"significant": abs(va - vb) > bar, "n": n, "rule": "difference_vs_spread"}


# ---------------------------------------------------------------- frozen pack additions

SYSTEM_KINDS = ("method", "baseline")   # one system is the new method in its own paper and a baseline elsewhere


def same_kind(a: str, b: str) -> bool:
    return a == b or (a in SYSTEM_KINDS and b in SYSTEM_KINDS)

def load_frozen(folder: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    names, ranges = [], []
    p = folder / "names_added.json"
    if p.exists():
        names = json.loads(p.read_text(encoding="utf-8"))["items"]
    p = folder / "ranges_added.jsonl"
    if p.exists():
        ranges = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    return names, ranges


def freeze(plans: list[dict[str, Any]], known: Known, frozen_names: list[dict[str, Any]],
           frozen_ranges: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Append new names and ranges of accepted proposals; frozen items win. A proposal whose name clashes with a
    frozen name of another kind is rejected (its plan gets ok False)."""
    names = {n["name"]: n for n in frozen_names}
    ranges = {(r["dataset"], r["measure"]): r for r in frozen_ranges}
    out_n, out_r, probs = list(frozen_names), list(frozen_ranges), []
    for pl in plans:
        if not pl["ok"]:
            continue
        p, qid = pl["proposal"], pl["question"]
        clash = [e["name"] for e in p["entities"] if e["name"] in names and not same_kind(names[e["name"]]["kind"], e["kind"])]
        if clash:
            pl["ok"] = False
            pl["errors"] = [f"{qid}: {n!r} is frozen as a {names[n]['kind']}" for n in clash]
            probs += pl["errors"]
            continue
        for e in p["entities"]:
            if e["name"] not in names:
                item = {"id": eid(e["name"]), "kind": e["kind"], "name": e["name"], "aliases": e.get("aliases", []),
                        "origin": "synthetic", "question": qid}
                names[e["name"]] = item
                out_n.append(item)
        for r in p["ranges"]:
            k = (r["dataset"], r["measure"])
            if k in known.ranges or k in ranges:
                continue
            item = {"format": "range-1", "dataset": r["dataset"], "measure": r["measure"], "low": r["low"],
                    "high": r["high"], "decimals": measure_decimals(r["measure"]), "origin": "synthetic",
                    "question": qid, "checked": False}
            ranges[k] = item
            out_r.append(item)
    return out_n, out_r, probs


# ---------------------------------------------------------------- papers

def paper_ids() -> dict[str, str]:
    out, i = {}, 0
    for t, n in PAPER_COUNTS.items():
        for _ in range(n):
            i += 1
            out[f"P{i}"] = t
    return out


def donors(seed: int, ptypes: dict[str, str], pack: Path = PACK) -> tuple[dict[str, str | None], list[str]]:
    d = json.loads((pack / "donors.json").read_text(encoding="utf-8"))
    synth = {}
    fs = pack / "forms_synthetic.jsonl"
    if fs.exists():
        for line in fs.read_text(encoding="utf-8").splitlines():
            if line.strip():
                c = json.loads(line)
                synth[c["id"]] = c
    out: dict[str, str | None] = {}
    probs = []
    pools = {}
    for t in ("method", "collection"):
        lst = list(d.get(t, []))
        random.Random(f"{seed}:donors:{t}").shuffle(lst)
        pools[t] = lst
    count: dict[str, int] = {}
    for pid, t in ptypes.items():
        count[t] = count.get(t, 0) + 1
        if t in pools:
            out[pid] = pools[t][count[t] - 1] if count[t] <= len(pools[t]) else None
        else:
            cid = f"S-{t}-{count[t]}"
            out[pid] = cid if cid in synth else None
        if out[pid] is None:
            probs.append(f"{pid}: no form card for a {t} paper yet"
                         + (f" (forms_synthetic.jsonl has no {cid})" if t not in pools else ""))
    return out, probs


def assign(plans: list[dict[str, Any]], questions: dict[str, dict[str, Any]], ptypes: dict[str, str]
           ) -> tuple[dict[str, dict[str, str]], list[str]]:
    """{question id: {slot: paper id}}; locked questions first, then practice, each in input order."""
    load = {p: 0 for p in ptypes}
    locked = {p: 0 for p in ptypes}
    owner: dict[str, str] = {}
    out, probs = {}, []
    order = [pl for pl in plans if pl["ok"] and questions[pl["question"]]["split"] == "locked"] + \
            [pl for pl in plans if pl["ok"] and questions[pl["question"]]["split"] != "locked"]
    for pl in order:
        qid, p = pl["question"], pl["proposal"]
        is_locked = questions[qid]["split"] == "locked"
        m: dict[str, str] = {}
        for s in p["papers"]:
            t = s["type"]
            ok = [pid for pid, tt in ptypes.items() if tt == t and pid not in m.values()
                  and load[pid] < MAX_QUESTIONS and (not is_locked or locked[pid] < MAX_LOCKED)]
            if not ok:
                break
            mine = [f["about"] for f in p["facts"] + p["traps"]
                    if f["kind"] == "result" and f["paper"] == s["slot"] and f["about_kind"] == "method"]
            pref = [owner[eid(a)] for a in mine if eid(a) in owner and owner[eid(a)] in ok]
            m[s["slot"]] = pref[0] if pref else min(ok, key=lambda x: (load[x], locked[x], int(x[1:])))
        if len(m) != len(p["papers"]):
            pl["ok"] = False
            pl["errors"] = [f"{qid}: no free {t} paper left (at most {MAX_LOCKED} locked and {MAX_QUESTIONS} "
                            "questions per paper)"]
            probs += pl["errors"]
            continue
        for slot, pid in m.items():
            load[pid] += 1
            locked[pid] += is_locked
            if ptypes[pid] == "method":
                for f in p["facts"] + p["traps"]:
                    if f["kind"] == "result" and f["paper"] == slot and f["about_kind"] == "method":
                        owner.setdefault(eid(f["about"]), pid)
        out[qid] = m
    return out, probs


# ---------------------------------------------------------------- world

def _rkey(f: dict[str, Any]) -> str:
    return json.dumps([f["about"], f["dataset"], f["measure"], f.get("setting") or {}, f.get("without")],
                      sort_keys=True)


def _ckey(f: dict[str, Any], group: str) -> str:
    scope = f["paper"] if group == "study" else None
    return json.dumps([group, scope, f.get("of"), f["field"], f.get("setting") or {}], sort_keys=True)


class World:
    def __init__(self, seed: int, known: Known, ptypes: dict[str, str]) -> None:
        self.seed, self.known, self.ptypes = seed, known, ptypes
        self.entities: dict[str, dict[str, Any]] = {}
        self.facts: list[dict[str, Any]] = []
        self.by_id: dict[str, dict[str, Any]] = {}
        self.n = {"R": 0, "N": 0, "H": 0, "A": 0}
        self.merge: dict[tuple[str, str], str] = {}      # (paper, key) -> fact id
        self.problems: list[str] = []
        self.values: dict[str, float] = {}               # one-value registry: result key -> value
        self.counts: dict[str, float] = {}               # count key -> value
        self.study_blocks: dict[tuple[str, Any], dict[str, Any]] = {}
        self.groups: dict[tuple[str, Any], list[str]] = {}
        self.cites: dict[str, set[str]] = {p: set() for p in ptypes}

    def entity(self, name: str, kind: str, aliases: list[str] | None = None, origin: str = "synthetic") -> str:
        i = eid(name)
        e = self.entities.get(i)
        if e is None:
            fields = measure_entity(name) if kind == "measure" else {}
            self.entities[i] = {"id": i, "kind": kind, "name": name, "aliases": list(aliases or []),
                                "fields": fields, "new": origin == "synthetic", "origin": origin}
        elif e["name"] != name or not same_kind(e["kind"], kind):
            self.problems.append(f"entity id {i} is used by {e['name']!r} ({e['kind']}) and {name!r} ({kind})")
        return i

    def new_id(self, letter: str) -> str:
        self.n[letter] += 1
        return f"{letter}{self.n[letter]}"

    def add(self, f: dict[str, Any], merge_key: tuple[str, str] | None) -> tuple[dict[str, Any], bool]:
        if merge_key and merge_key in self.merge:
            return self.by_id[self.merge[merge_key]], False
        self.facts.append(f)
        self.by_id[f["id"]] = f
        if merge_key:
            self.merge[merge_key] = f["id"]
        return f, True


def _origin(name: str, known: Known) -> str:
    o = (known.names.get(name) or {}).get("origin")
    return "webis" if o == "webis" else ("builtin" if o == "builtin" else "synthetic")


def _range_for(dataset: str, measure: str, known: Known, added: dict[tuple[str, str], dict[str, Any]]
               ) -> tuple[float, float]:
    r = known.ranges.get((dataset, measure)) or added.get((dataset, measure))
    if r:
        return r["low"], r["high"]
    if measure in STUDY_MEASURES:
        return STUDY_MEASURES[measure]["range"]
    raise KeyError(f"no range for {dataset} x {measure}")


def build_world(plans: list[dict[str, Any]], questions: dict[str, dict[str, Any]], slots: dict[str, dict[str, str]],
                seed: int, known: Known, names_added: list[dict[str, Any]], ranges_added: list[dict[str, Any]],
                ptypes: dict[str, str]) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    W = World(seed, known, ptypes)
    added_ranges = {(r["dataset"], r["measure"]): r for r in ranges_added}
    added_names = {n["name"]: n for n in names_added}
    studies = {pid: f"S{pid[1:]}" for pid in ptypes}
    qrows: list[dict[str, Any]] = []
    order = [pl for pl in plans if pl["ok"] and pl["question"] in slots]
    sib, absences = _siblings(order, slots)
    # 1. facts (no values yet)
    made: dict[str, dict[str, Any]] = {}     # qid -> {slot: fact id, owned: [...], conflict: [...]}
    for pl in order:
        qid, p, q = pl["question"], pl["proposal"], questions[pl["question"]]
        smap = slots[qid]
        decl = {e["name"]: e for e in p["entities"]}

        def ent(name: str, kind: str) -> str:
            n = added_names.get(name) or decl.get(name) or {}
            return W.entity(name, kind, n.get("aliases"), _origin(name, known))

        local: dict[str, str] = {}
        owned: list[str] = []
        conflict = q["type"] == "conflict"
        for f in [*p["facts"], *p["traps"]]:
            role = f.get("role") or ("not_reported" if f["kind"] == "not_reported" else "evidence")
            evid = role == "evidence"
            pid = smap.get(f.get("paper") or "")
            if f["kind"] in ("result", "not_reported"):
                sid = ent(f["about"], f["about_kind"])
                about = {W.entities[sid]["kind"]: sid}   # the system's one kind in the world (method or baseline)
                ds, ms = ent(f["dataset"], "dataset"), ent(f["measure"], "measure")
            if f["kind"] == "not_reported":
                w = {"id": W.new_id("A"), "kind": "absence", "role": "not_reported", "questions": [],
                     "about": about, "dataset": ds, "measure": ms, "origin": "synthetic"}
                if f.get("setting"):
                    w["setting"] = dict(f["setting"])
                W.add(w, None)
            elif f["kind"] == "result":
                w = {"id": W.new_id("R"), "kind": "result", "role": role, "questions": [qid] if evid else [],
                     "study": studies[pid], "about": about, "dataset": ds, "measure": ms, "value": None,
                     "spread": 0, "unit": unit_of(f["measure"]), "without": f.get("without"),
                     "decimals": measure_decimals(f["measure"]),
                     "setting": _fill_setting(f, pid, about, ds, ms, sib, absences, W.problems, qid),
                     "origin": "synthetic", "_range": _range_for(f["dataset"], f["measure"], known, added_ranges),
                     "_span": measure_bounds(f["measure"])[1] - measure_bounds(f["measure"])[0]}
                if role == "distractor":
                    w.update(near_miss_of=qid, differs_in=list(f.get("differs_in") or []))
                if conflict and evid:
                    w["_conflict"] = True
                # same paper and key -> one fact (a conflict fact too: it then is the earlier fact)
                mk = None if role == "prior" else (pid, _rkey(w))
                w, new = W.add(w, mk)
                if not new:
                    W.n["R"] -= 1
                    if evid:
                        if w["role"] == "evidence" and w["questions"]:
                            other = w["questions"]
                            spl = {questions[x]["split"] for x in other} | {q["split"]}
                            if len(spl) > 1:
                                W.problems.append(f"{qid}: fact {w['id']} is gold for practice and locked "
                                                  f"questions ({other + [qid]})")
                        w["role"] = "evidence"
                        w.pop("near_miss_of", None)
                        w.pop("differs_in", None)
                        if qid not in w["questions"]:
                            w["questions"].append(qid)
                else:
                    owned.append(w["id"])
            elif f["kind"] == "count":
                of = None
                if f.get("of"):
                    kind = known.kind(f["of"]) or (decl.get(f["of"]) or {}).get("kind") or \
                        (added_names.get(f["of"]) or {}).get("kind") or "dataset"
                    of = ent(f["of"], kind)
                lo, hi, d, unit = COUNT_RANGES[f["field"]]
                w = {"id": W.new_id("N"), "kind": "count", "role": role, "questions": [qid] if evid else [],
                     "group": f["group"], "paper": pid, "of": of, "field": f["field"],
                     "setting": dict(f.get("setting") or {}), "value": None, "unit": unit, "decimals": d,
                     "origin": "synthetic"}
                if role == "distractor":
                    w.update(near_miss_of=qid, differs_in=list(f.get("differs_in") or []))
                w, new = W.add(w, (pid, _ckey(w, f["group"])))
                if not new:
                    W.n["N"] -= 1
                    if evid:
                        w["role"] = "evidence"
                        w.pop("near_miss_of", None)
                        w.pop("differs_in", None)
                        if qid not in w["questions"]:
                            w["questions"].append(qid)
                else:
                    owned.append(w["id"])
                if f["group"] == "study" and f["field"] == "group_size":
                    g = W.groups.setdefault((pid, of), [])
                    if str(f["setting"]["group"]) not in g:
                        g.append(str(f["setting"]["group"]))
            elif f["kind"] == "test":
                w = {"id": W.new_id("H"), "kind": "test", "role": "evidence", "questions": [qid], "paper": pid,
                     "between": list(f["between"]), "test": ent(f["test"], "test"), "_test_name": f["test"],
                     "significant": None, "alpha": ALPHA, "origin": "synthetic"}
                W.add(w, None)
                owned.append(w["id"])
            local[f["slot"]] = w["id"]
            lvl = f.get("difficulty")
            if evid and lvl in LEVELS:
                w.setdefault("difficulty", lvl)
                if f.get("aliases"):
                    w.setdefault("aliases", list(f["aliases"]))
        # resolve slot references
        for f in [*p["facts"], *p["traps"]]:
            w = W.by_id[local[f["slot"]]]
            if f["kind"] == "test":
                w["between"] = [local[s] for s in f["between"]]
            if f.get("relative_to") and f.get("difficulty") == "D4":
                w.setdefault("relative_to", local[f["relative_to"]])
            if f.get("role") == "prior" and f.get("quotes"):
                w["quotes"] = local[f["quotes"]]
                src = W.by_id[w["quotes"]]
                W.cites[smap[f["paper"]]].add(_paper_of(src, studies))
        made[qid] = {"local": local, "owned": owned}
        spec = dict(p["spec"])
        qspec: dict[str, Any] = {}
        if q["type"] == "effect" and spec.get("method"):
            qspec["method"] = eid(spec["method"])
            if spec.get("by"):
                qspec["by"], qspec["base"] = spec["by"], spec.get("base")
        if q["type"] == "trend" and spec.get("by"):
            qspec["by"] = spec["by"]
        if q["type"] == "list":
            qspec["of"] = spec.get("of") or "subject"
        if q["type"] in NOT_REPORTED and spec.get("near") in local:
            qspec["near"] = local[spec["near"]]
        if q["type"] == "out_of_scope" and spec.get("name"):
            qspec["name"] = spec["name"]
        qfacts = [local[f["slot"]] for f in p["facts"]]
        qrows.append({"id": qid, "split": q["split"], "type": q["type"], "question": q["question"],
                      "papers": sorted({smap[s["slot"]] for s in p["papers"]}, key=lambda x: int(x[1:])),
                      "facts": list(dict.fromkeys(qfacts)), "spec": qspec, "difficulty": q.get("difficulty"),
                      "paper_type": q.get("paper_type")})
    # 2. values, question by question, redrawn until the gold has no problem
    world = _skeleton(W, studies, seed)
    qrow = {r["id"]: r for r in qrows}
    for pl in order:
        qid = pl["question"]
        _draw_question(W, world, qrow[qid], made[qid]["owned"], seed, studies)
    # 3. years: a quoted paper is older than the paper quoting it
    years = {pid: 2025 for pid in ptypes}
    for _ in range(len(ptypes)):
        for cit, srcs in W.cites.items():
            for s in srcs:
                if s and s != cit and years[s] >= years[cit]:
                    years[s] = years[cit] - 1
    for pid, pap in world["papers"].items():
        pap["year"] = years[pid]
        pap["cites"] = sorted((c for c in W.cites[pid] if c and c != pid), key=lambda x: int(x[1:]))
        pap["questions"] = [r["id"] for r in qrows if pid in r["papers"]]
        world["studies"][studies[pid]]["year"] = years[pid]
    for f in W.facts:
        for k in [k for k in f if k.startswith("_")]:
            del f[k]
    teams = _teams(W, qrows, questions, seed)
    world["entities"] = dict(sorted(W.entities.items()))
    world["questions"] = [{"id": r["id"], "text": r["question"], "about": {}, "answer": {"op": r["type"]},
                           "evidence_level": False, "overclaiming_papers": 0, "papers": r["papers"],
                           "facts": r["facts"]} for r in qrows]
    return world, qrows, W.problems, teams


SETTING_DEFAULTS = {"split": "test", "tuning": "default", "phase": "final"}


def _siblings(order: list[dict[str, Any]], slots: dict[str, dict[str, str]]
              ) -> tuple[dict[tuple[str, str, str], dict[str, list[Any]]], list[dict[str, Any]]]:
    """Per (paper, dataset, measure): every setting key any result there carries, with the values seen (in order);
    and every not_reported pair (entity ids), so a filled setting never reports one."""
    sib: dict[tuple[str, str, str], dict[str, list[Any]]] = {}
    absences = []
    for pl in order:
        p, smap = pl["proposal"], slots[pl["question"]]
        for f in [*p["facts"], *p["traps"]]:
            if f["kind"] == "not_reported":
                absences.append({"about": {f["about_kind"]: eid(f["about"])}, "dataset": eid(f["dataset"]),
                                 "measure": eid(f["measure"]), "setting": f.get("setting") or {}})
            elif f["kind"] == "result" and f.get("role") != "prior":
                k = (smap[f["paper"]], eid(f["dataset"]), eid(f["measure"]))
                for key, v in (f.get("setting") or {}).items():
                    sib.setdefault(k, {}).setdefault(key, []).append(v)
    return sib, absences


def _fill_setting(f: dict[str, Any], pid: str, about: dict[str, str], ds: str, ms: str,
                  sib: dict[tuple[str, str, str], dict[str, list[Any]]], absences: list[dict[str, Any]],
                  problems: list[str], qid: str) -> dict[str, Any]:
    """A result's setting with every key its siblings (same paper, dataset and measure) carry: a missing key gets
    its default (split test, tuning default, phase final), else the siblings' most common value, else the next one,
    never a value that would report a not_reported pair. Priors keep theirs (they quote another paper)."""
    st = dict(f.get("setting") or {})
    if f.get("role") == "prior":
        return st
    for key, seen in sorted(sib.get((pid, ds, ms), {}).items()):
        if key in st:
            continue
        counts: dict[str, tuple[int, int, Any]] = {}
        for i, v in enumerate(seen):
            c = counts.get(repr(v))
            counts[repr(v)] = (c[0] + 1, c[1], v) if c else (1, -i, v)
        cands = ([SETTING_DEFAULTS[key]] if key in SETTING_DEFAULTS else []) + \
            [v for _, _, v in sorted(counts.values(), key=lambda c: (-c[0], -c[1]))]
        for v in cands:
            trial = dict(st, **{key: v})
            if not any(list(a["about"].values()) == list(about.values()) and a["dataset"] == ds and a["measure"] == ms
                       and a["setting"] and all(trial.get(k) == x for k, x in a["setting"].items())
                       for a in absences):
                st = trial
                break
        else:
            problems.append(f"{qid}: no value for setting {key!r} of {f['slot']} avoids a not_reported pair")
    return st


TEAM_NAMES = ("Kestrel Lab", "Bramblewood IR Group", "Tidewater Search Lab", "Larchmont Retrieval Team")


def _teams(W: World, qrows: list[dict[str, Any]], questions: dict[str, dict[str, Any]], seed: int
           ) -> dict[str, dict[str, Any]]:
    """Each notebook paper with runs gets one team entity (kind team): the name a question gives
    (entities.settings.team) for a question of that paper, else a seeded made-up name. Each of its runs gets
    fields.team = the team's id, so the paper can name the team."""
    out: dict[str, dict[str, Any]] = {}
    used: set[str] = set()
    for pid in sorted((p for p, t in W.ptypes.items() if t == "notebook"), key=lambda x: int(x[1:])):
        runs = sorted({f["about"]["run"] for f in W.facts if f["kind"] == "result" and "run" in f["about"]
                       and _fact_paper(f) == pid})
        if not runs:
            continue
        name, qid = None, None
        for r in qrows:
            ents = questions[r["id"]].get("entities") or {}
            st = ents.get("settings") if isinstance(ents.get("settings"), dict) else ents   # v1 nested, v2 flat
            if pid in r["papers"] and isinstance(st, dict) and isinstance(st.get("team"), str):
                name, qid = st["team"], r["id"]
                break
        if name is None or name in used:
            free = [n for n in TEAM_NAMES if n not in used]
            name = random.Random(f"{seed}:team:{pid}").choice(free)
        used.add(name)
        tid = W.entity(name, "team", [], "synthetic")
        for run in runs:
            W.entities[run]["fields"].setdefault("team", tid)
        out[pid] = {"id": tid, "name": name, "runs": runs, "question": qid}
    return out


def _fact_paper(f: dict[str, Any]) -> str:
    return f"P{f['study'][1:]}" if f.get("study") else (f.get("paper") or "")


def _paper_of(f: dict[str, Any], studies: dict[str, str]) -> str:
    if f.get("paper"):
        return f["paper"]
    inv = {s: p for p, s in studies.items()}
    return inv.get(f.get("study") or "", "")


def _skeleton(W: World, studies: dict[str, str], seed: int) -> dict[str, Any]:
    papers = {pid: {"id": pid, "title": f"(title to be written: {t.replace('_', ' ')} paper {pid})",
                    "authors": ["(to be named)"], "year": 2025, "venue": VENUE[t], "studies": [studies[pid]],
                    "cites": [], "questions": []} for pid, t in W.ptypes.items()}
    st = {s: {"id": s, "paper": pid, "year": 2025, "runs": RUNS[W.ptypes[pid]], "question": None}
          for pid, s in studies.items()}
    return {"format": "paperfactory.world/1", "dataset": "webis-plan", "seed": seed,
            "schema": {"kinds": SCHEMA_KINDS, "result_about": ["method", "baseline", "condition", "run"],
                       "measure_kind": "measure"},
            "entities": W.entities, "papers": papers, "studies": st, "facts": W.facts, "questions": []}


def _study_block(W: World, pid: str, of: Any) -> dict[str, Any]:
    k = (pid, of)
    if k not in W.study_blocks:
        rng = random.Random(f"{W.seed}:study:{pid}:{of}")
        lo, hi, _, _ = COUNT_RANGES["recruited"]
        groups = W.groups.get(k, [])
        r = int(draw(max(lo, 6 * max(1, len(groups))), hi, 0, rng))
        e = int(draw(*COUNT_RANGES["excluded"][:2], 0, rng))
        e = min(e, r // 4)
        kept = r - e
        sizes: dict[str, int] = {}
        if groups:
            cuts = sorted(rng.sample(range(1, kept), len(groups) - 1)) if len(groups) > 1 else []
            bounds = [0, *cuts, kept]
            sizes = {g: bounds[i + 1] - bounds[i] for i, g in enumerate(groups)}
        sp = int(draw(*COUNT_RANGES["scale_points"][:2], 0, rng))
        W.study_blocks[k] = {"recruited": r, "excluded": e, "kept": kept, "groups": sizes, "scale_points": sp}
    return W.study_blocks[k]


def _draw_result(f: dict[str, Any], rng: random.Random, forbidden: list[float], ptype: str) -> None:
    lo, hi = f["_range"]
    f["value"] = draw(lo, hi, f["decimals"], rng, forbidden)
    if RUNS[ptype] > 1 or ptype == "user_study":
        w = hi - lo
        a, b = (0.1 * w, 0.3 * w) if ptype == "user_study" else (0.02 * w, 0.08 * w)
        f["spread"] = draw(a, b, f["decimals"], rng)
    else:
        f["spread"] = 0


def _draw_question(W: World, world: dict[str, Any], q: dict[str, Any], owned: list[str], seed: int,
                   studies: dict[str, str]) -> None:
    inv = {s: p for p, s in studies.items()}
    facts = [W.by_id[i] for i in owned]
    results = [f for f in facts if f["kind"] == "result"]
    trend_ids = set(q["facts"]) if q["type"] == "trend" else set()
    last: list[str] = []
    for attempt in range(ATTEMPTS):
        rng = random.Random(f"{seed}:{q['id']}:{attempt}")
        # results: registry first (one value per key), priors after their source
        taken = {_rkey(W.by_id[x]) for x in q["facts"] if q["type"] == "conflict" and x not in owned
                 and W.by_id[x]["kind"] == "result"}
        for f in sorted(results, key=lambda f: f.get("role") == "prior"):
            ptype = W.ptypes[inv[f["study"]]]
            k = _rkey(f)
            if f.get("_conflict") and k in W.values and k not in taken:
                taken.add(k)
                _draw_result(f, rng, W.known.forbidden, ptype)
                f["value"] = W.values[k]
                continue
            if f.get("role") == "prior":
                src = W.by_id.get(f.get("quotes") or "")
                _draw_result(f, rng, W.known.forbidden, ptype)
                if src is not None and src.get("value") is not None:
                    f["value"], f["spread"] = src["value"], src["spread"]
            elif k in W.values and not (f.get("_conflict") and k in taken):
                # a conflict fact too takes an existing value; a second conflict fact of that key disagrees
                _draw_result(f, rng, W.known.forbidden, ptype)
                f["value"] = W.values[k]
            else:
                _draw_result(f, rng, W.known.forbidden, ptype)
        tr = [f for f in results if f["id"] in trend_ids]
        if len(tr) >= 3 and q["spec"].get("by"):
            by = q["spec"]["by"]
            vals = sorted(f["value"] for f in tr)
            if rng.random() < 0.5:
                vals.reverse()
            for f, v in zip(sorted(tr, key=lambda f: f["setting"][by]), vals):
                f["value"] = v
        # counts
        for f in facts:
            if f["kind"] != "count":
                continue
            k = _ckey(f, f["group"])
            if f["group"] == "study" and f["field"] in ("recruited", "excluded", "kept", "group_size",
                                                         "scale_points"):
                b = _study_block(W, f["paper"], f["of"])
                f["value"] = b["groups"].get(str(f["setting"].get("group"))) if f["field"] == "group_size" \
                    else b[f["field"]]
            elif f["field"] == "rank":
                f["value"] = None
            elif k in W.counts:
                f["value"] = W.counts[k]
            else:
                lo, hi, d, _ = COUNT_RANGES[f["field"]]
                v = draw(lo, hi, d, rng)
                f["value"] = int(v) if d == 0 else v
        for f in facts:
            if f["kind"] == "count" and f["field"] == "rank":
                _rank(W, f, rng)
        # tests
        for f in facts:
            if f["kind"] == "test":
                a, b = (W.by_id[x] for x in f["between"])
                ptype = W.ptypes[f["paper"]]
                n = RUNS[ptype]
                if ptype == "user_study":
                    kept = [g["value"] for g in W.facts if g["kind"] == "count" and g.get("paper") == f["paper"]
                            and g["field"] == "kept" and g.get("value")]
                    n = kept[0] // 2 if kept else STUDY_N
                s = significance(f["_test_name"], a, b, n, a.get("_span", 1.0))
                f["significant"] = s["significant"]
                f["n"] = s["n"]
                f["rule"] = s["rule"]
                if "p" in s:
                    f["p"] = s["p"]
                else:
                    f.pop("p", None)
        # gold and level checks
        world["facts"] = W.facts
        _, probs = answer_for(q, world)
        for f in results:
            r = W.by_id.get(f.get("relative_to") or "")
            if r is not None and r.get("value") is not None and Decimal(str(r["value"])) == Decimal(str(f["value"])):
                probs.append(f"{q['id']}: D4 fact {f['id']} equals its reference {r['id']}")
        if not probs:
            for f in results:
                if f.get("role") != "prior":    # conflict facts too: the first value of a key is the world's
                    W.values.setdefault(_rkey(f), f["value"])
            for f in facts:
                if f["kind"] == "count" and f["group"] != "study" and f["field"] != "rank":
                    W.counts.setdefault(_ckey(f, f["group"]), f["value"])
            return
        last = probs
    W.problems += [f"{q['id']}: after {ATTEMPTS} draws: {p}" for p in last]


def _rank(W: World, f: dict[str, Any], rng: random.Random) -> None:
    run = [g for g in W.facts if g["kind"] == "result" and f["of"] in (g["about"].get("run"), g["about"].get("baseline"))
           and g.get("value") is not None and _fact_paper(g) == f["paper"]]
    if not run:
        W.problems.append(f"{f['id']}: rank has no result of run {f['of']} in {f['paper']}")
        return
    r = run[0]
    tk = json.dumps(["campaign", None, r["dataset"], "teams", {}], sort_keys=True)
    teams = W.counts.get(tk)
    if teams is None:
        lo, hi, _, _ = COUNT_RANGES["teams"]
        teams = int(draw(lo, hi, 0, rng))
        W.counts[tk] = teams
    lo, hi = r["_range"] if "_range" in r else (0.0, 1.0)
    others = [draw(lo, hi, r["decimals"], rng) for _ in range(int(teams) - 1)]
    up = measure_entity(W.entities[r["measure"]]["name"])["higher_is_better"]
    better = sum(1 for v in others if (v > r["value"] if up else v < r["value"]))
    f["value"] = 1 + better
    f["basis"] = {"result": r["id"], "teams": int(teams), "others": others}


# ---------------------------------------------------------------- top level

def read_questions(path: Path) -> list[dict[str, Any]]:
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("questions", [])
    return list(data or [])


def build(questions: list[dict[str, Any]], out: Path, seed: int, proposer: Any, known: Known | None = None,
          workers: int = 8, max_repairs: int = 2) -> dict[str, Any]:
    known = known or load_known()
    qs = {q["id"]: q for q in questions}
    if len(qs) != len(questions):
        raise ValueError("question ids repeat")
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        plans = list(ex.map(lambda q: check_.plan_question(q, known, proposer, max_repairs), questions))
    out.mkdir(parents=True, exist_ok=True)
    frozen_n, frozen_r = load_frozen(out)
    names_added, ranges_added, probs = freeze(plans, known, frozen_n, frozen_r)
    ptypes = paper_ids()
    slots, p2 = assign(plans, qs, ptypes)
    probs += p2
    world, qrows, p3, teams = build_world(plans, qs, slots, seed, known, names_added, ranges_added, ptypes)
    have = {n["name"] for n in names_added}
    for pid, t in sorted(teams.items(), key=lambda x: int(x[0][1:])):      # team names are frozen like others
        if t["name"] not in have:
            names_added.append({"id": t["id"], "kind": "team", "name": t["name"], "aliases": [],
                                "origin": "synthetic", "question": t["question"]})
            have.add(t["name"])
    # titles and authors: the writer's seeded templates (factplan), so plan and paper agree
    from paperfactory import factplan
    for pid, t in ptypes.items():
        title, _ = factplan.title_and_brief(world, pid, t, seed)
        world["papers"][pid].update(title=title, authors=factplan.authors(pid, seed))
    probs += p3
    donor, dprobs = donors(seed, ptypes)
    world_errs = ir.check_world(world, known.forbidden)
    gold, gprobs = gold_rows(qrows, world)
    split = {r["id"]: r["split"] for r in qrows}
    for g in gold:
        g["split"] = split[g["id"]]
    # gold recomputes from the written world (a JSON round trip)
    w2 = json.loads(json.dumps(world))
    again, _ = gold_rows(json.loads(json.dumps(qrows)), w2)
    recompute = [g["id"] for g, h in zip(gold, again) if not same_answer(g["answer"], h["answer"])]
    # practice and locked share no gold fact
    used: dict[str, set[str]] = {"practice": set(), "locked": set()}
    for r in qrows:
        if r["type"] not in NOT_REPORTED:
            used[r["split"]] |= set(r["facts"])
    shared = sorted(used["practice"] & used["locked"])
    locked_per = {pid: sum(1 for r in qrows if r["split"] == "locked" and pid in r["papers"]) for pid in ptypes}
    levels: dict[str, dict[str, int]] = {"practice": {}, "locked": {}}
    for r in qrows:
        if r.get("difficulty"):
            levels[r["split"]][r["difficulty"]] = levels[r["split"]].get(r["difficulty"], 0) + 1
    # write
    write_json(out / "world.json", world)
    write_text(out / "questions.jsonl", "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                                                for r in qrows))
    write_text(out / "gold.jsonl", "".join(json.dumps(g, ensure_ascii=False, sort_keys=True) + "\n" for g in gold))
    write_json(out / "names_added.json", {"format": "names-added-1", "items": names_added})
    write_text(out / "ranges_added.jsonl", "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                                                   for r in ranges_added))
    for pid, t in ptypes.items():
        fids = [f for f in world["facts"] if _fact_paper(f) == pid]
        write_json(out / "plans" / f"{pid}.json", {
            "format": "fact-plan-1", "paper": pid, "type": t, "donor": donor[pid],
            "title": world["papers"][pid]["title"], "authors": world["papers"][pid]["authors"],
            **({"team": {"id": teams[pid]["id"], "name": teams[pid]["name"], "runs": teams[pid]["runs"]}}
               if pid in teams else {}),
            "year": world["papers"][pid]["year"], "cites": world["papers"][pid]["cites"],
            "questions": [{"id": r["id"], "split": r["split"], "type": r["type"]} for r in qrows
                          if pid in r["papers"]],
            "facts": [{"id": f["id"], "kind": f["kind"], "role": f["role"], "questions": f["questions"],
                       **{k: f[k] for k in ("difficulty", "aliases", "relative_to", "quotes", "near_miss_of",
                                            "differs_in") if k in f}} for f in fids]})
    log = []
    for pl in plans:
        attempts = []
        for a in pl["attempts"]:
            call = {k: v for k, v in a["call"].items() if k not in ("seconds", "cached")}
            attempts.append({"call": call, "proposal": a["proposal"], "errors": a["errors"]})
            log.append({"question": pl["question"], **a["call"]})
        write_json(out / "proposals" / f"{pl['question']}.json",
                   {"question": pl["question"], "ok": pl["ok"], "errors": pl["errors"], "attempts": attempts})
    nfacts = {k: sum(1 for f in world["facts"] if f["kind"] == k) for k in ("result", "count", "test", "absence")}
    report = {
        "format": "plan-report-1", "seed": seed, "questions": len(questions),
        "proposals_ok": sum(pl["ok"] for pl in plans),
        "proposals_failed": sorted(pl["question"] for pl in plans if not pl["ok"]),
        "repairs": sum(max(0, len(pl["attempts"]) - 1) for pl in plans),
        "questions_in_world": len(qrows), "facts": nfacts,
        "facts_by_role": {r: sum(1 for f in world["facts"] if f["role"] == r)
                          for r in ("evidence", "distractor", "prior", "not_reported", "background")},
        "papers_used": sorted({p for r in qrows for p in r["papers"]}, key=lambda x: int(x[1:])),
        "locked_per_paper": locked_per, "levels": levels,
        "names_added": len(names_added), "ranges_added": len(ranges_added),
        "gold_rows": len(gold), "checks": {
            "world": world_errs, "gold": gprobs, "gold_recomputes": not recompute, "gold_recompute_diff": recompute,
            "practice_locked_shared_facts": shared,
            "max_locked_per_paper": max(locked_per.values() or [0]) <= MAX_LOCKED,
            "build": probs, "donors": dprobs},
        "ok": not (world_errs or gprobs or recompute or shared or probs),
    }
    write_json(out / "report.json", report)
    write_json(out / "run-log.json", log)
    return report
