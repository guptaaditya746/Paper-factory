"""General questions with gold by code, for a corpus built with variety and user requests.

    python -m paperfactory.grow general --run <run> --out <dir> [--n 81]

Questions name no paper and no setting unless needed. Where the papers hold several values for what a question
asks (default and tuned runs, the original and the reproduced run), the gold lists them all (`kind: values`, the
default run as `default`): a right answer notes every point, or gives the default value and says that others exist.
Five types, with these families:
  lookup      all_values (every reported value of one system on one collection), abstract_gain (a relative gain
              stated only in an abstract), headline (a number the 4th/5th paper of a line states: total queries,
              task-time change, best rank)
  difference  repro_gap (published vs reproduced), gain_over_bm25 (every reported value minus BM25)
  best        best_default (highest default run over all papers of a line, per collection and measure)
  trend       sweep (a curve over re-ranked candidates, printed in a table)
  list        above_threshold (systems whose every default value is at or above a threshold)
plus `user` questions: the question + answer pairs of the request forms, with the gold recomputed from the facts
and compared with the user's answer (`user_answer`, `matches`).
"""
from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path

from paperfactory.grow.questions import direction

QUOTA = {"lookup": 21, "difference": 15, "best": 15, "trend": 15, "list": 15}


def v(f: dict) -> float:
    return float(f["value"])


def fact_view(f: dict) -> dict:
    return {k: f[k] for k in ("paper", "about", "measure", "on", "setting", "value", "shown", "spans", "where")}


class Corpus:
    def __init__(self, world: dict, facts: list[dict]) -> None:
        self.w, self.facts = world, facts
        self.tables = world["tables"]
        self.out: list[dict] = []

    def F(self, papers: list[str], **want) -> list[dict]:
        return [f for f in self.facts if f["paper"] in papers and f["printed"] and all(f.get(k) == x for k, x in want.items())]

    def table_kind(self, f: dict) -> str:
        t = f["where"].get("table")
        return self.tables[t]["kind"] if t else ""

    def add(self, line: dict, typ: str, family: str, question: str, gold: dict, tests: str, **more) -> None:
        gold.setdefault("pool_facts", list(gold["answer_facts"]))
        gold.setdefault("alternatives", [gold["answer_facts"]])
        used = set(gold["pool_facts"]) | {x for alt in gold["alternatives"] for x in alt}
        by = {f["id"]: f for f in self.facts}
        self.out.append({"line": line["n"], "family": family, "type": typ, "question": question, "tests": tests,
                         "derived_by": "code (paperfactory.grow.general over facts.jsonl)", **gold,
                         "facts": {i: fact_view(by[i]) for i in sorted(used)}, **more})


def runs(c: Corpus, papers: list[str], s: str, on: str, m: str, depth: int, default_only: bool = False) -> list[dict]:
    """Every reported effectiveness value of a system on a collection: main, reproduction and sweep tables, not
    ablations, other depths of a sweep or validation runs."""
    out = []
    for f in c.F(papers, kind="result", about=s, on=on, measure=m):
        st = f["setting"]
        if st.get("without") or st.get("stage") or st.get("depth", depth) not in (depth, 1000):
            continue
        if default_only and (st.get("params", "default") != "default" or st.get("depth", depth) != depth):
            continue
        out.append(f)
    return out


def line_papers(line: dict) -> list[str]:
    return list(line["papers"].values())


def all_values(c: Corpus, line: dict) -> None:
    (A, B, _Z), (m1, m2), depth, ps = line["sets"], line["measures"], line["depth"], line_papers(line)
    for s, on, m in ((f"{line['X'][0]}-large", A, m1), (line["baselines"][0], B, m2)):
        fs = runs(c, ps, s, on, m, depth)
        if not fs:
            continue
        vals = sorted({f["value"] for f in fs}, key=float)
        own = [f for f in fs if f["setting"].get("params") == "default" and f["setting"].get("depth", depth) == depth
               and not f["run_of"] and not f["extra"].get("reported_in")]
        c.add(line, "lookup", "all_values", f"What {m} does {s} achieve on {on}?",
              {"kind": "values", "answer": vals, "default": own[0]["value"] if own else None, "answer_facts": [f["id"] for f in fs]},
              f"{len(vals)} distinct reported values (settings and papers); a right answer notes all or the default with a note")


def abstract_gain(c: Corpus, line: dict) -> None:
    p1 = line["papers"].get("method1")
    for f in c.F([p1], kind="derived"):
        if f["extra"].get("form") == "relative":
            word = "improvement over" if v(f) >= 0 else "shortfall against"
            c.add(line, "lookup", "abstract_gain",
                  f"What relative {word} its strongest baseline do the authors of {f['about'].rsplit('-', 1)[0]} report for "
                  f"{f['about']} on {f['on']}?",
                  {"kind": "value", "answer": f["value"], "abs_ok": True, "answer_facts": [f["id"]],
                   "alternatives": [[f["id"]], f["extra"]["of"]]},
                  "stated in the abstract only (as a percentage); can also be computed from the two table cells")


def headline(c: Corpus, line: dict) -> None:
    for kind in ("resource", "user_study", "notebook"):
        pid = line["papers"].get(kind)
        if not pid:
            continue
        for f in c.F([pid], kind="derived") + c.F([pid], kind="mention"):
            form = f["extra"].get("form")
            if kind == "resource" and form == "sum":
                q = f"How many queries do the collections {', '.join(line['sets'])} hold together?"
            elif kind == "user_study" and form == "relative":
                q = f"By what percentage did {f['about']} change mean task time compared with the plain result list?"
            elif kind == "notebook" and form == "ordinal":
                q = f"At which rank did the best run of team {line['team']} place in the official ranking of its campaign?"
            else:
                continue
            c.add(line, "lookup", "headline", q,
                  {"kind": "value", "answer": f["value"], "abs_ok": True, "answer_facts": [f["id"]],
                   "alternatives": [[f["id"]], f["extra"]["of"]]}, f"headline number ({form}) of the abstract; also derivable")


def repro_gap(c: Corpus, line: dict) -> None:
    pid = line["papers"].get("comparison")
    for f in c.F([pid], kind="delta"):
        if c.table_kind(f) == "reproduction" and f["about"].endswith("-large"):
            c.add(line, "difference", "repro_gap",
                  f"How far did the re-run {f['measure'].replace('change in ', '')} of {f['about']} on {f['on']} land from the "
                  f"value its authors had published?",
                  {"kind": "value", "answer": f["value"], "abs_ok": True, "answer_facts": [f["id"]]},
                  "reproduction table; computing it from reported and reproduced values also works")
            return


def gain_over_bm25(c: Corpus, line: dict) -> None:
    A, m1, depth, ps = line["sets"][0], line["measures"][0], line["depth"], line_papers(line)
    s = f"{line['X'][1]}-large"
    bm = {f["value"] for f in runs(c, ps, "BM25", A, m1, depth)}
    fs = runs(c, ps, s, A, m1, depth)
    if len(bm) != 1 or not fs:
        return
    b = float(next(iter(bm)))
    bmf = [f["id"] for f in runs(c, ps, "BM25", A, m1, depth)]
    diffs = sorted({f"{v(f) - b:.3f}" for f in fs}, key=float)
    own = [f for f in fs if f["setting"].get("params") == "default" and f["setting"].get("depth") == depth and not f["run_of"]]
    c.add(line, "difference", "gain_over_bm25", f"How much higher is the {m1} of {s} than that of BM25 on {A}?",
          {"kind": "values", "answer": diffs, "default": f"{v(own[0]) - b:.3f}" if own else None,
           "answer_facts": [f["id"] for f in fs] + bmf, "alternatives": [[f["id"], bmf[0]] for f in fs]},
          f"{len(diffs)} differences, one per reported value of {s}; BM25 is the same everywhere")


def defaults(c: Corpus, line: dict, on: str, m: str) -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = defaultdict(list)
    for f in c.F(line_papers(line), kind="result", on=on, measure=m):
        st = f["setting"]
        if st.get("params", "default") == "default" and st.get("depth", line["depth"]) == line["depth"] \
                and not st.get("without") and not st.get("stage") and "params" in st:
            by[f["about"]].append(f)
    return by


def best_default(c: Corpus, line: dict) -> None:
    (A, B, _Z), (m1, m2) = line["sets"], line["measures"]
    for on, m in ((A, m1), (B, m2)):
        by = defaults(c, line, on, m)
        tops = sorted(((max(v(f) for f in fs), s) for s, fs in by.items()), reverse=True)
        if len(tops) < 2 or tops[0][0] == tops[1][0]:
            continue
        win = tops[0][1]
        wf = [f for f in by[win] if v(f) == tops[0][0]]
        c.add(line, "best", "best_default", f"Which system reaches the highest {m} on {on} with default settings?",
              {"kind": "name", "answer": win, "value": wf[0]["value"], "answer_facts": [wf[0]["id"]],
               "alternatives": [[f["id"]] for f in wf], "pool_facts": [f["id"] for fs in by.values() for f in fs]},
              f"over all papers of the line ({len(by)} systems); tuned and deeper runs do not count")


def sweep(c: Corpus, line: dict) -> None:
    for k in ("method1", "method2"):
        pid = line["papers"].get(k)
        for t in c.tables.values():
            if t["paper"] != pid or t["kind"] != "sweep":
                continue
            for m in line["measures"]:
                fs = sorted((f for f in c.F([pid], kind="result", measure=m) if f["where"].get("table") == t["id"]),
                            key=lambda f: f["setting"]["depth"])
                if len(fs) < 4:
                    continue
                ys = [v(f) for f in fs]
                c.add(line, "trend", "sweep", f"How does the {m} of {fs[0]['about']} on {fs[0]['on']} change as more "
                                              f"candidates are re-ranked?",
                      {"kind": "trend", "answer": direction(ys), "values": [f["value"] for f in fs], "answer_facts": [f["id"] for f in fs]},
                      f"sweep table over {len(fs)} depths")


def above_threshold(c: Corpus, line: dict) -> None:
    (A, B, _Z), (m1, m2) = line["sets"], line["measures"]
    rng = random.Random(f"thr-{line['n']}")
    for on, m in ((A, m2), (B, m1)):
        by = defaults(c, line, on, m)
        spans = sorted((min(v(f) for f in fs), max(v(f) for f in fs), s) for s, fs in by.items())
        gaps = []
        for lo in sorted({x[0] for x in spans}):         # thresholds no system straddles
            above = [s for a, _b, s in spans if a >= lo]
            below_top = max((b for a, b, s in spans if a < lo), default=None)
            if below_top is not None and lo - below_top >= 0.004 and 2 <= len(above) <= 5:
                gaps.append((round((lo + below_top) / 2, 3), above))
        if not gaps:
            continue
        thr, names = rng.choice(gaps)
        c.add(line, "list", "above_threshold", f"Which systems reach a {m} of at least {thr:.3f} on {on} with default settings?",
              {"kind": "names", "answer": sorted(names), "answer_facts": [f["id"] for s in names for f in by[s]],
               "pool_facts": [f["id"] for fs in by.values() for f in fs]},
              "complete list over all papers of the line; every reported default value of a listed system is above")


def user_questions(c: Corpus, line: dict, req: dict) -> None:
    """The user's own questions; the gold is recomputed from the facts (original runs, as the form defines)."""
    depth, ps = line["depth"], [line["papers"]["method1"], line["papers"]["method2"]]

    def orig(s: str, on: str, m: str, which: str = "default") -> list[dict]:
        return [f for f in c.F(ps, kind="result", about=s, on=on, measure=m) if not f["run_of"]
                and f["setting"].get("params") == which and f["setting"].get("depth", depth) == depth
                and not f["setting"].get("without") and c.table_kind(f) != "sweep"]

    from paperfactory.grow.request import systems
    for q in req["questions"]:
        on, m, t = q.get("on"), q.get("measure"), q["type"]
        if t == "lookup":
            fs = orig(q["system"], on, m, q.get("setting", "default"))
            gold = {"kind": "value", "answer": fs[0]["value"] if len({f["value"] for f in fs}) == 1 else None,
                    "answer_facts": [fs[0]["id"]] if fs else [], "alternatives": [[f["id"]] for f in fs]}
            got = gold["answer"]
        elif t == "difference":
            a, b = orig(q["system"], on, m), orig(q["vs"], on, m)
            got = f"{v(a[0]) - v(b[0]):.3f}" if a and b else None
            gold = {"kind": "value", "answer": got, "abs_ok": True, "answer_facts": [a[0]["id"], b[0]["id"]] if a and b else []}
        elif t in ("best", "list"):
            by = {s: orig(s, on, m) for s in systems(req)}
            by = {s: fs for s, fs in by.items() if fs}
            if t == "best":
                tops = sorted(((v(fs[0]), s) for s, fs in by.items()), reverse=True)
                got = tops[0][1] if tops[0][0] > tops[1][0] else None
                gold = {"kind": "name", "answer": got, "value": by[got][0]["value"] if got else None,
                        "answer_facts": [by[got][0]["id"]] if got else [], "pool_facts": [f["id"] for fs in by.values() for f in fs]}
            else:
                got = sorted(s for s, fs in by.items() if v(fs[0]) >= float(q["above"]))
                gold = {"kind": "names", "answer": got, "answer_facts": [by[s][0]["id"] for s in got],
                        "pool_facts": [f["id"] for fs in by.values() for f in fs]}
        else:
            fs = sorted((f for f in c.F(ps, kind="result", about=q["system"], on=on, measure=m) if c.table_kind(f) == "sweep"),
                        key=lambda f: f["setting"]["depth"])
            got = direction([v(f) for f in fs]) if fs else None
            gold = {"kind": "trend", "answer": got, "values": [f["value"] for f in fs], "answer_facts": [f["id"] for f in fs]}
        want = sorted(q["answer"]) if t == "list" else q["answer"]
        ok = got == want if t not in ("lookup", "difference") else got is not None and abs(float(got) - float(want)) < 0.0005
        typ = {"lookup": "lookup", "difference": "difference", "best": "best", "trend": "trend", "list": "list"}[t]
        c.add(line, typ, "user", q["question"], gold, f"user request {req['id']}", user_answer=q["answer"], matches=ok)


FAMILIES = [all_values, abstract_gain, headline, repro_gap, gain_over_bm25, best_default, sweep, above_threshold]


def build(world: dict, facts: list[dict]) -> list[dict]:
    c = Corpus(world, facts)
    reqs = {r["id"]: r for r in world.get("requests", [])}
    for line in world["lines"]:
        if line.get("request") in reqs:
            user_questions(c, line, reqs[line["request"]])
        for fam in FAMILIES:
            fam(c, line)
    return c.out


def choose(cands: list[dict], seed: int = 7, quota: dict[str, int] = QUOTA) -> list[dict]:
    """User questions first, then the other families round-robin over lines until each type's quota is met."""
    rng = random.Random(seed)
    picked = [q for q in cands if q["family"] == "user" and q.get("matches")]
    for typ, n in quota.items():
        have = sum(1 for q in picked if q["type"] == typ)
        pool = [q for q in cands if q["type"] == typ and q["family"] != "user"]
        rng.shuffle(pool)
        pool.sort(key=lambda q: sum(1 for x in picked if x["line"] == q["line"]))
        by_line: dict[int, list[dict]] = defaultdict(list)
        for q in pool:
            by_line[q["line"]].append(q)
        while have < n and any(by_line.values()):
            for ln in sorted(by_line, key=lambda x: (sum(1 for q in picked if q["line"] == x), x)):
                if by_line[ln] and have < n:
                    picked.append(by_line[ln].pop(0))
                    have += 1
    return picked


def save(run: Path, out: Path, name: str = "general") -> dict:
    world = json.loads((run / "world.json").read_text(encoding="utf-8"))
    facts = [json.loads(x) for x in (run / "facts.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    cands = build(world, facts)
    qs = choose(cands)
    out.mkdir(parents=True, exist_ok=True)
    gold = {}
    with (out / f"{name}.questions.jsonl").open("w", encoding="utf-8") as fh:
        for i, q in enumerate(qs, 1):
            qid = f"g{i:02d}"
            fh.write(json.dumps({"qid": qid, "question": q["question"]}, ensure_ascii=False) + "\n")
            gold[qid] = q
    (out / f"{name}.gold.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")
    users = [q for q in cands if q["family"] == "user"]
    rep = {"candidates": len(cands), "chosen": len(qs),
           "by_type": {t: sum(1 for q in qs if q["type"] == t) for t in QUOTA},
           "by_family": {f: sum(1 for q in qs if q["family"] == f) for f in sorted({q["family"] for q in qs})},
           "user_questions": len(users), "user_answers_hold": sum(1 for q in users if q.get("matches")),
           "user_mismatch": [{"q": q["question"], "user": q["user_answer"], "papers": q["answer"]} for q in users if not q.get("matches")]}
    (out / f"{name}.report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep
