"""Long-answer questions with gold by code: the answer is several points, each a fact or a small group of facts.

    python -m paperfactory.grow.long --run <run> --out <dir> [--per 2]

Gold `kind: points`: `points` is a list of {label, values, facts}; a point is covered when the answer states one of
its `values` (all of them when `all` is set) (a default value is listed first) and cites a span of one of its `facts`. Score = covered / all.
Five families, `per` questions each (lines picked by a fixed seed):
  summary      how one system performs on every collection it was tested on (one measure, default runs)
  compare      two systems of one efficiency table: effectiveness, latency and index size, with who is better
  user_study   what one user study finds: the interface against the plain list on task time, SUS and success rate,
               and how many participants were analysed
  reproduction how closely the reproduced values on one collection match the published ones (one point per system)
  setup        how a new method is set up in its own papers (every setup fact of the method)
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from paperfactory.grow.general import Corpus, fact_view, line_papers, v


def point(label: str, fs: list[dict], first: str | None = None) -> dict:
    vals = sorted({f["value"] for f in fs}, key=float)
    if first in vals:
        vals.remove(first)
        vals.insert(0, first)
    return {"label": label, "values": vals, "facts": [f["id"] for f in fs]}


def plain(st: dict, depth: int) -> bool:
    return st.get("params", "default") == "default" and st.get("depth", depth) == depth \
        and not st.get("without") and not st.get("stage")


class Long(Corpus):
    def add_points(self, line: dict, family: str, question: str, points: list[dict], tests: str) -> None:
        by = {f["id"]: f for f in self.facts}
        ids = sorted({i for p in points for i in p["facts"]}, key=lambda x: int(x[1:]))
        self.out.append({"line": line["n"], "family": family, "type": "long", "question": question, "tests": tests,
                         "derived_by": "code (paperfactory.grow.long over facts.jsonl)", "kind": "points",
                         "points": points, "answer_facts": ids, "facts": {i: fact_view(by[i]) for i in ids}})


def summary(c: Long, line: dict) -> None:
    s, depth, ps = f"{line['X'][0]}-large", line["depth"], line_papers(line)
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for f in c.F(ps, kind="result", about=s):
        if f["on"] and plain(f["setting"], depth) and c.table_kind(f) not in ("sweep", "ablation"):
            by[(f["measure"], f["on"])].append(f)
    cover: dict[str, list[str]] = defaultdict(list)
    for m, on in by:
        cover[m].append(on)
    m = max(cover, key=lambda k: (len(cover[k]), k == line["measures"][0]))
    if len(cover[m]) < 3:
        return
    pts = []
    for on in sorted(cover[m]):
        fs = by[(m, on)]
        own = [f for f in fs if not f["run_of"] and not f["extra"].get("reported_in")]
        pts.append(point(f"{m} on {on}", fs, own[0]["value"] if own else None))
    c.add_points(line, "summary", f"How does {s} perform in {m} across the collections it was tested on?", pts,
                 f"{len(pts)} collections; default runs from every paper (own, re-run and cited); sweeps and ablations left out")


def compare(c: Long, line: dict) -> None:
    for k in ("method1", "method2", "comparison"):
        pid = line["papers"].get(k)
        tabs = [t for t in c.tables.values() if t["paper"] == pid and t["kind"] == "efficiency"]
        if not tabs:
            continue
        eff = [f for f in c.F([pid]) if f["where"].get("table") == tabs[0]["id"]]
        names = list(dict.fromkeys(f["about"] for f in eff))
        ours = [n for n in names if n.endswith("-large")]
        a = ours[0] if ours else names[0]
        for b in sorted(names, key=lambda n: n == "BM25"):
            if b == a:
                continue
            on = next(f["on"] for f in eff if f["about"] == a)
            m = line["measures"][0]
            q = {n: [f for f in c.F([pid], kind="result", about=n, on=on, measure=m)
                     if plain(f["setting"], line["depth"]) and c.table_kind(f) in ("results", "reproduction")] for n in (a, b)}
            if not q[a] or not q[b]:
                continue
            pts = []
            for meas, fa, fb, high in ((f"{m} on {on}", q[a][0], q[b][0], True),
                                       *((meas, *[next(f for f in eff if f["about"] == n and f["measure"] == meas) for n in (a, b)], False)
                                         for meas in ("latency per query", "index size"))):
                win = a if (v(fa) > v(fb)) == high else b
                if v(fa) == v(fb):
                    win = "tie"
                pts.append({"label": f"{meas}: {a} {fa['shown']} {fa['unit']} vs {b} {fb['shown']} {fb['unit']}; better: {win}",
                            "values": [fa["value"], fb["value"]], "winner": win, "facts": [fa["id"], fb["id"]]})
            c.add_points(line, "compare", f"How do {a} and {b} compare in effectiveness, speed and index size on {on}?", pts,
                         "three points, each needs both values and who is better (higher effectiveness, lower latency and size)")
            return


def user_study(c: Long, line: dict) -> None:
    pid = line["papers"].get("user_study")
    if not pid:
        return
    fs = c.F([pid])
    allp = [f for f in fs if f["kind"] == "result" and f["setting"] == {"group": "all participants"}]
    ui = next(f["about"] for f in allp if f["about"] != "List UI")
    pts = []
    for m in ("task time", "SUS", "success rate"):
        x = [f for f in allp if f["measure"] == m]
        a = next(f for f in x if f["about"] == ui)
        b = next(f for f in x if f["about"] == "List UI")
        better = ui if (v(a) < v(b)) == (m == "task time") else "List UI"
        pts.append({"label": f"{m}: {ui} {a['shown']} {a['unit']} vs List UI {b['shown']} {b['unit']}; better: {better}",
                    "values": [a["value"], b["value"]], "winner": better, "facts": [a["id"], b["id"]]})
    an = [f for f in fs if f["measure"] == "analysed"]
    pts.append(point("participants analysed", an))
    c.add_points(line, "user_study", f"What does the user study of {ui} find?", pts,
                 "all participants: three measures against the plain list, and the number analysed; subgroups are extra")


def reproduction(c: Long, line: dict) -> None:
    pid = line["papers"].get("comparison")
    tabs = [t for t in c.tables.values() if t["paper"] == pid and t["kind"] == "reproduction"]
    if not tabs:
        return
    fs = [f for f in c.F([pid]) if f["where"].get("table") == tabs[0]["id"]]
    pts = []
    for d in (f for f in fs if f["kind"] == "delta"):
        rep = next(f for f in fs if f["about"] == d["about"] and f["kind"] == "result" and f["extra"].get("reported_in"))
        rer = next(f for f in fs if f["about"] == d["about"] and f["kind"] == "result" and not f["extra"].get("reported_in"))
        pts.append({"label": f"{d['about']}: published {rep['shown']}, reproduced {rer['shown']}, gap {d['shown']}",
                    "values": [d["value"]], "abs_ok": True, "facts": [d["id"], rep["id"], rer["id"]]})
    m, on = fs[0]["measure"], fs[0]["on"]
    c.add_points(line, "reproduction", f"How closely do the reproduced {m} results on {on} match the published ones?", pts,
                 f"one point per system of the reproduction table ({len(pts)}); the gap, or both values")


def setup(c: Long, line: dict) -> None:
    X = line["X"][0]
    fs = [f for f in c.F(line_papers(line), kind="setup") if f["about"] in (X, f"{X}-large")]
    if len(fs) < 2:
        return
    by: dict[str, list[dict]] = defaultdict(list)
    for f in fs:
        by[f["measure"].replace(" per query", "") + (f" on {f['on']}" if f["on"] else "")].append(f)
    pts = []
    for k in sorted(by):
        p = point(k, by[k])
        if len(p["values"]) > 1:                     # a setup table listing every depth of a sweep
            p.update(label=k.replace("candidates re-ranked", "re-ranking depths tried"), all=True)
        pts.append(p)
    c.add_points(line, "setup", f"How is {X} set up in its experiments?", pts,
                 f"{len(pts)} setup facts of the method (candidates re-ranked, runs per configuration)")


FAMILIES = [summary, compare, user_study, reproduction, setup]


def build(world: dict, facts: list[dict]) -> list[dict]:
    c = Long(world, facts)
    for line in world["lines"]:
        for fam in FAMILIES:
            fam(c, line)
    return c.out


def choose(cands: list[dict], per: int = 2, seed: int = 11) -> list[dict]:
    rng = random.Random(seed)
    out, used = [], set()
    for fam in FAMILIES:
        pool = [q for q in cands if q["family"] == fam.__name__ and 3 <= len(q["points"]) <= 8]
        rng.shuffle(pool)
        pool.sort(key=lambda q: q["line"] in used)
        for q in pool[:per]:
            out.append(q)
            used.add(q["line"])
    return out


def save(run: Path, out: Path, per: int = 2, name: str = "long") -> dict:
    world = json.loads((run / "world.json").read_text(encoding="utf-8"))
    facts = [json.loads(x) for x in (run / "facts.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    cands = build(world, facts)
    qs = choose(cands, per)
    out.mkdir(parents=True, exist_ok=True)
    gold = {}
    with (out / f"{name}.questions.jsonl").open("w", encoding="utf-8") as fh:
        for i, q in enumerate(qs, 1):
            qid = f"l{i:02d}"
            fh.write(json.dumps({"qid": qid, "question": q["question"]}, ensure_ascii=False) + "\n")
            gold[qid] = q
    (out / f"{name}.gold.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")
    rep = {"candidates": {f.__name__: sum(q["family"] == f.__name__ for q in cands) for f in FAMILIES},
           "chosen": len(qs), "points": sum(len(q["points"]) for q in qs)}
    (out / f"{name}.report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--per", type=int, default=2)
    a = ap.parse_args()
    print(json.dumps(save(a.run, a.out, a.per), indent=1))
