"""python -m paperfactory.idea --request <request.json> --out <dir> [--workers 30] [--words 3500] [--questions 20]

idea → private world.json → three papers (Haiku prose, code-rendered displays) → private ledger + checks + blind
verification, with repair of only the affected sections → questions with gold from world.json and the ledger.

Public:  <out>/papers/P*.md, <out>/questions.jsonl (qid and question only)
Private: <out>/private/{world.json, ledger.jsonl, gold.jsonl, rejected.jsonl, checks.json}, <out>/trace.md"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from paperfactory.grow.__main__ import claude
from paperfactory.idea import bench as B, draft as D, ledger as L, world as W
from paperfactory.idea.draft import item_text


def dump(path: Path, x) -> None:
    path.write_text(json.dumps(x, ensure_ascii=False, indent=1), encoding="utf-8")


def jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def fix_message(world: dict, f: dict) -> str:
    it = f.get("item")
    if f["kind"] == "blind_not_stated":
        return f"a reader could not find statement {it}; state it plainly in one sentence inside its marks: " \
               f"{item_text(world, it)['text']}"
    if f["kind"] == "fidelity_unexpected":
        return f"statement {it} must match the earlier paper: {item_text(world, it)['text']}"
    if f["kind"] == "misquote_not_detected":
        r = item_text(world, it)
        return f"statement {it} must state the gain with the exact number {r['number']['stated']:.3f}, as written: {r['text']}"
    return f["detail"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--request", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=30)
    ap.add_argument("--words", type=int, default=3500)
    ap.add_argument("--questions", type=int, default=20)
    a = ap.parse_args()
    t0 = time.time()
    req = json.loads(a.request.read_text(encoding="utf-8"))
    priv = a.out / "private"
    (a.out / "papers").mkdir(parents=True, exist_ok=True)
    priv.mkdir(exist_ok=True)
    ask = claude(a.out / "calls.jsonl")
    calls: list = []

    # 1. world
    world = W.make(ask, req, a.words, calls)
    dump(priv / "world.json", world)
    print(f"world: {len(world['claims'])} claims, {len(world['artifacts'])} artifacts, "
          f"{len(world['restatements'])} restatements, {len(world['discrepancies'])} planted discrepancies", flush=True)

    # 2. papers
    jobs = D.jobs(world)
    wlog: list = []
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        bodies = dict(zip([(j["paper"], j["index"]) for j in jobs], pool.map(lambda j: D.write(ask, world, j, wlog), jobs)))
    print(f"written: {sum(x['ok'] for x in wlog)}/{len(wlog)} sections pass code checks", flush=True)

    # 3. ledger, checks, blind verification; repair only flagged sections (2 rounds)
    rounds = []
    for rnd in range(3):
        mds, spans, secs = {}, [], []
        for p in world["papers"]:
            md, sp, se = D.assemble(world, p["id"], [bodies[(p["id"], i)] for i in range(len(p["sections"]))])
            mds[p["id"]] = md
            spans += sp
            secs += se
            (a.out / "papers" / f"{p['id']}.md").write_text(md, encoding="utf-8")
        ledger, flags = L.build(world, mds, spans, secs, jobs)
        blind, bflags = L.blind(ask, world, mds, ledger)
        flags += bflags
        rounds.append({"round": rnd, "flags": flags})
        print(f"round {rnd}: {len(ledger)} ledger rows, {len(flags)} flags", flush=True)
        todo: dict[tuple, list[str]] = {}
        for f in flags:
            if f.get("section"):
                todo.setdefault((f["paper"], f["section"]), []).append(fix_message(world, f))
        if not todo or rnd == 2:
            break
        fix = [j for j in jobs if (j["paper"], j["section"]["h"]) in todo]
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            new = list(pool.map(lambda j: D.write(ask, world, j, wlog, todo[(j["paper"], j["section"]["h"])],
                                                  bodies[(j["paper"], j["index"])]), fix))
        for j, b in zip(fix, new):
            bodies[(j["paper"], j["index"])] = b
    jsonl(priv / "ledger.jsonl", ledger)

    # 4. questions
    qs, rejected = B.make(ask, world, ledger, mds, a.questions, calls)
    jsonl(a.out / "questions.jsonl", [{"qid": q["qid"], "question": q["question"]} for q in qs])
    jsonl(priv / "gold.jsonl", qs)
    jsonl(priv / "rejected.jsonl", rejected)
    dump(priv / "checks.json", {"model_calls": calls, "sections": wlog, "rounds": rounds, "blind": blind})
    (a.out / "trace.md").write_text(trace(world, ledger, qs, mds), encoding="utf-8")

    report = {"seconds": round(time.time() - t0), "calls": ask.stats,
              "papers": {p: len(md.split()) for p, md in mds.items()},
              "sections_ok": f"{sum(1 for x in wlog[:len(jobs)] if x['ok'])}/{len(jobs)} first pass",
              "flags_per_round": [len(r["flags"]) for r in rounds], "final_flags": rounds[-1]["flags"],
              "questions": len(qs), "by_type": {t: sum(q["type"] == t for q in qs) for t in sorted({q["type"] for q in qs})},
              "rejected": [{"type": r["type"], "target": r.get("key") or r.get("target"), "why": r["why"]} for r in rejected]}
    dump(a.out / "report.json", report)
    print(json.dumps({k: report[k] for k in ("seconds", "papers", "sections_ok", "flags_per_round", "questions", "by_type")}, indent=1))


def trace(world: dict, ledger: list[dict], qs: list[dict], mds: dict[str, str]) -> str:
    """One complete path: a world.json item → where it was published → the gold answer that rests on it."""
    q = next((q for q in qs if q["type"] == "citation_accuracy" and q["gold"]["verdict"] == "inaccurate"), qs[0] if qs else None)
    if q is None:
        return "No accepted question to trace.\n"
    rows = {r["id"]: r for r in ledger}
    out = [f"# Trace for {q['qid']}\n", f"**Question (public):** {q['question']}\n"]
    item = q["target"].split(":")[0]
    try:
        x = item_text(world, item)
        out.append(f"## 1. world.json item `{item}`\n\n```json\n{json.dumps(x, ensure_ascii=False, indent=1)}\n```\n")
        d = [d for d in world["discrepancies"] if d["item"] == item]
        if d:
            out.append(f"Planted discrepancy:\n\n```json\n{json.dumps(d[0], ensure_ascii=False, indent=1)}\n```\n")
        pl = [p for p in world["placements"] if p["item"] == item]
        out.append("Planned placement: " + "; ".join(f"{p['paper']} · {p['section']} · {p['role']}" for p in pl) + "\n")
    except KeyError:
        pass
    out.append("## 2. Where it was published (ledger)\n")
    for lid in q["support"]:
        r = rows[lid]
        if r["type"] == "statement":
            out.append(f"- `{lid}` statement `{r['item']}` ({r['role']}) in {r['paper']} · {r['section']}, characters "
                       f"{r['span'][0]}–{r['span'][1]}:\n  > {r['text']}\n  (check: `{mds[r['paper']][r['span'][0]:r['span'][1]] == r['text']}`)"
                       + (f"\n  source statements: {r.get('source')}, source cells: {r.get('source_cells')}" if r.get("source") is not None else ""))
        else:
            out.append(f"- `{lid}` cell of `{r['item']}`: {r['paper']} {r['label']}, row “{r['row']}”, column “{r['col']}” = "
                       f"`{r['text']}` (world.json: `{r['world']}`)")
    g = q["gold"]
    out.append(f"\n## 3. Gold (private)\n\n- asks: **{q['asks']}**; verdict: **{g['verdict']}** (options: {', '.join(g['options'])})")
    for i, p in enumerate(g["points"]):
        out.append(f"- point {i}{' (needed for full credit)' if i in g['full_credit'] else ''}: {p['text']} ← {', '.join(p['ledger'])}")
    out.append(f"\n## 4. Blind answer from the published excerpts only\n\n- answer: {q['blind']['answer']}\n- reason: {q['blind']['reason']}\n")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()
