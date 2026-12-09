"""User-first papers: a form with names and question + answer pairs becomes one research line of three papers.

    {"id": "legal-rerank", "method": "Quillrank", "followup": "Brinsift",
     "benchmarks": ["Ved-Legal", "Mor-Patents", "Tal-Forum"],          # in-domain A, in-domain B, out-of-domain Z
     "baselines": ["Kessnet", "Orbdex", "Pellora"], "measures": ["nDCG@10", "MRR@10"], "depth": 100, "year": 2023,
     "notes": "optional free text the introduction may use",
     "questions": [
       {"type": "lookup", "question": "...", "system": "Quillrank-large", "on": "Ved-Legal", "measure": "nDCG@10",
        "setting": "default", "answer": "0.512"},
       {"type": "difference", "question": "...", "system": "Quillrank-large", "vs": "BM25", "on": ..., "measure": ...,
        "answer": "0.074"},                                            # system minus vs, default runs
       {"type": "best", "question": "...", "on": ..., "measure": ..., "answer": "Brinsift-large"},
       {"type": "trend", "question": "...", "system": "Quillrank-large", "on": <benchmark A>, "measure": ...,
        "answer": "rising"},                                           # rising | falling | peak, over re-ranked candidates
       {"type": "list", "question": "...", "on": ..., "measure": ..., "above": 0.45, "answer": ["...", "..."]}]}

The three papers: the method paper of `method`, the follow-up paper of `followup` (compares with the first), and a
reproducibility study of both. Every answer is about the runs as originally reported (default parameters at the
paper's re-ranking depth unless `setting` is "tuned"). Code turns each answer into fixed values (`pin`) before any
paper is planned; the rest of the world is filled by the seeded generator as usual. `check` recomputes every answer
from the planned values and refuses the request (ValueError, before any writing) when answers clash or a question
is outside what the three papers can hold. After writing, general.py recomputes every answer again from the facts
with their character spans.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from paperfactory.grow import world as W

MEASURES = {"nDCG@10", "nDCG@20", "MRR@10", "MAP", "P@10", "Recall@100"}
TYPES = {"lookup", "difference", "best", "trend", "list"}
SHAPES = {"rising", "falling", "peak"}


def load(folder: Path) -> list[dict]:
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(Path(folder).glob("*.json"))]


def systems(r: dict) -> list[str]:
    """Every system the three papers report on the in-domain collections (default runs of the original papers)."""
    xs = [r["method"], r["followup"]]
    return ["BM25", "BM25+RM3", *r["baselines"], *[f"{x}-{v}" for x in xs for v in ("base", "large")]]


def setting(w: W.World, line: dict, s: str, which: str = "default") -> dict:
    if w.entities[s]["family"] == "lexical":
        return {"params": "default"}
    return {"params": which, "depth": line["depth"]}


def validate(r: dict) -> list[str]:
    """Problems with the form itself (names, measures, question types), before anything is built."""
    bad = []
    for k in ("id", "method", "followup", "benchmarks", "baselines", "measures", "questions"):
        if not r.get(k):
            bad.append(f"missing field: {k}")
    if bad:
        return bad
    if len(r["benchmarks"]) != 3 or len(r["baselines"]) != 3 or len(r["measures"]) != 2:
        bad.append("give 3 benchmarks (in-domain, in-domain, out-of-domain), 3 baselines and 2 measures")
    bad += [f"unknown measure {m} (use one of {', '.join(sorted(MEASURES))})" for m in r["measures"] if m not in MEASURES]
    if r.get("depth", 100) not in (50, 100, 200):
        bad.append("depth must be 50, 100 or 200")
    names = systems(r)
    for i, q in enumerate(r["questions"], 1):
        t = q.get("type")
        if t not in TYPES:
            bad.append(f"question {i}: type must be one of {sorted(TYPES)}")
            continue
        if q.get("on") not in r["benchmarks"][:2]:
            bad.append(f"question {i}: 'on' must be one of the two in-domain benchmarks {r['benchmarks'][:2]}")
        if q.get("measure") not in r["measures"]:
            bad.append(f"question {i}: 'measure' must be one of {r['measures']}")
        for key in ("system", "vs"):
            if key in q and q[key] not in names:
                bad.append(f"question {i}: unknown system {q[key]} (known: {', '.join(names)})")
        if t == "lookup" and q.get("setting", "default") == "tuned" and q.get("system") not in (f"{r['method']}-large", f"{r['followup']}-large"):
            bad.append(f"question {i}: only the two large systems have tuned runs in their own papers")
        if t == "best" and q.get("answer") not in names:
            bad.append(f"question {i}: the answer must be one of the systems {names}")
        if t == "trend":
            if q.get("answer") not in SHAPES:
                bad.append(f"question {i}: a trend answer is one of {sorted(SHAPES)}")
            if q.get("system") not in (f"{r['method']}-large", f"{r['followup']}-large") or q.get("on") != r["benchmarks"][0]:
                bad.append(f"question {i}: the depth curve exists only for the two large systems on {r['benchmarks'][0]}")
        if t == "list" and (not isinstance(q.get("answer"), list) or any(x not in names for x in q["answer"])):
            bad.append(f"question {i}: a list answer is a list of known systems")
        if t in ("lookup", "difference"):
            try:
                v = float(q["answer"])
                if not (0.05 <= v <= 0.97 if t == "lookup" else -0.5 <= v <= 0.5):
                    bad.append(f"question {i}: answer {v} is outside the possible range")
            except (KeyError, TypeError, ValueError):
                bad.append(f"question {i}: the answer must be a number")
    return bad


class Pins:
    """Fixed values in the world's memo. The first pin of a neural system moves its hidden skill so that its other
    values (other collections, tuned, ablations) stay near the pinned one."""

    def __init__(self, w: W.World, line: dict) -> None:
        self.w, self.line = w, line
        self.fixed: dict[tuple, float] = {}

    def key(self, s: str, on: str, m: str, st: dict) -> tuple:
        return (s, on, m, tuple(sorted(st.items())), "")

    def value(self, s: str, on: str, m: str, which: str = "default") -> float:
        return self.w.score(s, on, m, setting(self.w, self.line, s, which))

    def pin(self, s: str, on: str, m: str, v: float, which: str = "default") -> None:
        st = setting(self.w, self.line, s, which)
        k = self.key(s, on, m, st)
        if k in self.fixed and abs(self.fixed[k] - v) > 1e-9:
            raise ValueError(f"two answers need different values for {s} on {on} ({m}): {self.fixed[k]:.3f} and {v:.3f}")
        e = self.w.entities[s]
        if e["family"] != "lexical" and not any(x[0] == s for x in self.fixed):
            e["skill"] = round(e["skill"] + v - self.w.score(s, on, m, st), 3)
            for old in [x for x in self.w.memo if x[0] == s and x[1] in self.line["sets"]]:
                del self.w.memo[old]
        self.w.memo[k] = round(v, 3)
        self.fixed[k] = round(v, 3)

    def freeze(self, names: list[str], on: str, m: str) -> None:
        """Keep the values a decision was made on: a later pin of these systems moves no skill (see pin)."""
        for s in names:
            if not self.is_fixed(s, on, m):
                self.pin(s, on, m, self.value(s, on, m))

    def is_fixed(self, s: str, on: str, m: str, which: str = "default") -> bool:
        return self.key(s, on, m, setting(self.w, self.line, s, which)) in self.fixed


def nudge(w: W.World, *parts: Any) -> float:
    return round(0.003 + 0.008 * W.h(w.seed, "nudge", *parts), 3)


def line_for(w: W.World, n: int, r: dict) -> dict:
    """The research line of a request, with every answer fixed in the world before the papers are planned."""
    bad = validate(r)
    if bad:
        raise ValueError(f"request {r.get('id')}: " + "; ".join(bad))
    line = W.make_line(w, n, {"sets": r["benchmarks"], "baselines": r["baselines"], "X": [r["method"], r["followup"]],
                              "measures": r["measures"], "depth": r.get("depth", 100), "year": r.get("year")})
    line["user"], line["request"] = True, r["id"]
    qs = r["questions"]
    line["force_sweep"] = any(q["type"] == "trend" for q in qs)
    pins = Pins(w, line)
    order = {"lookup": 0, "difference": 1, "trend": 2, "best": 3, "list": 4}
    for q in sorted(qs, key=lambda q: order[q["type"]]):
        on, m = q["on"], q["measure"]
        if q["type"] == "lookup":
            pins.pin(q["system"], on, m, float(q["answer"]), q.get("setting", "default"))
        elif q["type"] == "difference":
            a, b, d = q["system"], q["vs"], float(q["answer"])
            if pins.is_fixed(a, on, m) and not pins.is_fixed(b, on, m):
                pins.pin(b, on, m, pins.value(a, on, m) - d)
            else:
                pins.freeze([b], on, m)
                pins.pin(a, on, m, pins.value(b, on, m) + d)
        elif q["type"] == "trend":
            w.entities[q["system"]]["curve"] = q["answer"]
        elif q["type"] == "best":
            top, others = q["answer"], [s for s in systems(r) if s != q["answer"]]
            if pins.is_fixed(top, on, m):
                for s in others:
                    if pins.value(s, on, m) >= pins.value(top, on, m) and not pins.is_fixed(s, on, m):
                        pins.pin(s, on, m, pins.value(top, on, m) - nudge(w, s, on, m))
            else:
                hi = max(pins.value(s, on, m) for s in others)
                if pins.value(top, on, m) <= hi:
                    pins.pin(top, on, m, hi + nudge(w, top, on, m))
            pins.freeze(systems(r), on, m)
        elif q["type"] == "list":
            thr, want = float(q["above"]), set(q["answer"])
            for s in systems(r):
                v = pins.value(s, on, m)
                if s in want and v < thr + 0.002 and not pins.is_fixed(s, on, m):
                    pins.pin(s, on, m, thr + nudge(w, s, on, m))
                elif s not in want and v > thr - 0.002 and not pins.is_fixed(s, on, m):
                    pins.pin(s, on, m, thr - nudge(w, s, on, m))
            pins.freeze(systems(r), on, m)
    line["pins"] = {f"{k[0]} | {k[1]} | {k[2]} | {dict(k[3]).get('params')}": v for k, v in pins.fixed.items()}
    return line


def answer_now(w: W.World, line: dict, r: dict, q: dict) -> Any:
    """The answer the planned world gives (before writing): the same rule general.py applies to the facts."""
    on, m = q.get("on"), q.get("measure")
    val = lambda s, which="default": w.score(s, on, m, setting(w, line, s, which))      # noqa: E731
    if q["type"] == "lookup":
        return f"{val(q['system'], q.get('setting', 'default')):.3f}"
    if q["type"] == "difference":
        return f"{val(q['system']) - val(q['vs']):.3f}"
    if q["type"] == "best":
        vs = sorted(((val(s), s) for s in systems(r)), reverse=True)
        return vs[0][1] if vs[0][0] > vs[1][0] else None
    if q["type"] == "list":
        return sorted(s for s in systems(r) if val(s) >= float(q["above"]))
    if q["type"] == "trend":
        from paperfactory.grow.questions import direction
        depths = sorted({10, 50, 100, 500, 1000, line["depth"]})
        return direction([w.score(q["system"], on, m, {"params": "default", "depth": x}) for x in depths])
    return None


def same(q: dict, got: Any) -> bool:
    if q["type"] in ("lookup", "difference"):
        return got is not None and abs(float(got) - float(q["answer"])) < 0.0005
    if q["type"] == "list":
        return got == sorted(q["answer"])
    return got == q["answer"]


def check(w: W.World, line: dict, r: dict) -> None:
    """Every answer must hold in the planned world; otherwise the request is refused before any paper is written."""
    bad = [f"'{q['question'][:70]}': wanted {q['answer']}, the world gives {answer_now(w, line, r, q)}"
           for q in r["questions"] if not same(q, answer_now(w, line, r, q))]
    if bad:
        raise ValueError(f"request {r['id']}: the answers clash: " + "; ".join(bad))
    line["checked"] = len(r["questions"])
    if r.get("notes"):
        p = w.papers[line["papers"]["method1"]]
        intro = next(s for s in p["sections"] if "Introduction" in s["h"])
        intro["items"].append({"kind": "claim", "say": r["notes"]})
