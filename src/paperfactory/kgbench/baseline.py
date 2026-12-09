"""Paper-first BASELINE for a matched comparison with the knowledge-guided pipeline.

    idea -> short paper plan (1 Haiku call) -> each paper written directly from idea + plan -> the SAME downstream
    as `generate --question-first`: question candidates -> gold -> blind validation -> select -> `_write_outputs`.

No study graph, briefs, knowledge generation or integrity repair. Because the downstream code expects a study
(question points, attribution targets, paper links), a STUB study is built mechanically from the plan: one point per
paper (its planned contribution) and one attribution point per planned citation. It holds nothing the plan did not
say. The manifest is marked "pipeline": "baseline_paper_first".

    uv run python -m paperfactory.kgbench.baseline --idea "..." --out ../../runs/kgbench/baseline_001
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from paperfactory.kgbench import papers as papers_, study as study_
from paperfactory.kgbench import generate as G
from paperfactory.kgbench.llm import Config, StageError, ask_json, ask_text, cached

PIPELINE = "baseline_paper_first"
STAGE_PROMPTS = {**G.STAGE_PROMPTS, "plan": ["baseline_plan"], "papers": ["baseline_paper"]}


# ---------------------------------------------------------------- plan

def check_plan(plan: Any, n_papers: int) -> list[str]:
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"]
    ps, cites = plan.get("papers"), plan.get("cites")
    if not isinstance(ps, list) or not all(isinstance(p, dict) for p in ps):
        return ["papers must be a list of objects"]
    if not isinstance(cites, list) or not all(isinstance(c, dict) for c in cites):
        return ["cites must be a list of objects"]
    f = []
    if len(ps) != n_papers:
        f.append(f"need exactly {n_papers} papers, got {len(ps)}")
    ids = [p.get("id") for p in ps]
    if not all(isinstance(i, str) and re.fullmatch(study_.PAPER_ID, i) for i in ids):
        f.append("paper ids must look like PaperA (letters and digits, starting with a letter)")
    if len(set(map(str, ids))) != len(ids):
        f.append("paper ids must be unique")
    for p in ps:
        if not isinstance(p.get("year"), int) or isinstance(p.get("year"), bool):
            f.append(f"{p.get('id')}: year must be an integer")
        for k in ("title", "contribution"):
            if not isinstance(p.get(k), str) or not p[k].strip():
                f.append(f"{p.get('id')}: {k} must be a non-empty string")
    if f:
        return f
    pos = {p["id"]: i for i, p in enumerate(ps)}
    years = [p["year"] for p in ps]
    if years != sorted(years):
        f.append("papers must be listed oldest first: years must not decrease")
    seen = set()
    for c in cites:
        a, b = c.get("from"), c.get("to")
        if a not in pos or b not in pos:
            f.append(f"cite {a}->{b}: unknown paper id")
            continue
        if pos[b] >= pos[a]:
            f.append(f"cite {a}->{b}: a paper may cite only an earlier paper (papers are listed oldest first)")
        elif ps[pos[b]]["year"] > ps[pos[a]]["year"]:
            f.append(f"cite {a}->{b}: a paper may not cite a paper from a later year")
        if (a, b) in seen:
            f.append(f"cite {a}->{b}: duplicate")
        seen.add((a, b))
        if c.get("kind") not in study_.LINK_KINDS:
            f.append(f"cite {a}->{b}: kind must be one of {study_.LINK_KINDS}")
        if not isinstance(c.get("how"), str) or not c["how"].strip():
            f.append(f"cite {a}->{b}: how must be a non-empty string")
    if not f and len(ps) > 1 and not study_._connected([p["id"] for p in ps], list(cites)):
        f.append("every paper must be connected to the others through the cites")
    return f


def make_plan(idea: dict, cfg: Config) -> dict:
    return ask_json(cfg, "plan", "baseline_plan", lambda o: check_plan(o, cfg.n_papers), idea=idea["text"],
                    n_papers=str(cfg.n_papers), kinds=", ".join(study_.LINK_KINDS))


def stub_study(plan: dict, idea: dict) -> dict:
    """The study-shaped object the shared downstream code needs, built only from the plan (see module doc)."""
    props, n = [], 0

    def add(**kw):
        nonlocal n
        n += 1
        props.append({"id": f"K{n:02d}", "scope": "", "status": "proposed", "fidelity": None, "design": None,
                      "attributes_to": None, "about": None, "relations": [], **kw})
    for p in plan["papers"]:
        add(paper=p["id"], type="Contribution", statement=p["contribution"])
    for c in plan["cites"]:
        add(paper=c["from"], type="AttributedClaim", attributes_to=c["to"], statement=c["how"])
    cites = {p["id"]: [c["to"] for c in plan["cites"] if c["from"] == p["id"]] for p in plan["papers"]}
    return {"id": "baseline", "baseline_stub": True,
            "papers": [{"id": p["id"], "title": p["title"], "year": p["year"], "role": "", "cites": cites[p["id"]],
                        "contribution": p["contribution"], "method": ""} for p in plan["papers"]],
            "links": [{"from": c["from"], "to": c["to"], "kind": c["kind"], "note": c["how"]} for c in plan["cites"]],
            "entities": [], "designs": [], "propositions": props, "measurements": [], "derived": []}


# ---------------------------------------------------------------- papers

def abstract_of(md: str) -> str:
    m = re.search(r"^#{2,}\s*(?:\d+[.)]?\s*)?abstract\s*$(.*?)(?=^#{1,}\s|\Z)", md, re.I | re.M | re.S)
    return (m.group(1) if m else md).strip()[:2500]


def check_paper(md: str, title: str, cited: list[dict], paper: dict | None = None,
                collection: list[dict] | None = None) -> list[str]:
    """The paper checks that do not need a brief: title line, sections, no URLs, length, cited titles, and (with
    `paper` and `collection` given) the shared citation integrity check `papers.check_citations`."""
    fails = []
    first = next((ln for ln in md.splitlines() if ln.strip()), "")
    if not first.startswith("# ") or title.lower() not in first.lower():
        fails.append(f"the first line must be the title as '# {title}'")
    heads = [re.sub(r"^[\d.]+\s*", "", m.group(1)).lower() for m in papers_.HEAD.finditer(md)]
    for need in ("abstract", "introduction", "references"):
        if not any(h.startswith(need) for h in heads):
            fails.append(f"missing section: {need.capitalize()}")
    if not any(papers_.CONCLUDING.search(h) for h in heads if not h.startswith("references")):
        fails.append("missing a concluding section (for example Conclusion or Discussion)")
    main, refs = papers_._split_refs(md)
    if papers_.DOI.search(main):
        fails.append("no DOIs, 'doi' or URLs allowed")
    if len(md.split()) < papers_.MIN_WORDS:
        fails.append(f"too short: write at least {papers_.MIN_WORDS} words")
    for c in cited:
        if c["title"].lower() not in main.lower():
            fails.append(f"cite the earlier paper by its full title in the text: {c['title']}")
        if c["title"].lower() not in refs.lower():
            fails.append(f"References must list: {c['title']} ({c['year']})")
    if paper and collection:
        fails += papers_.check_citations(md, paper, collection, [c["title"] for c in cited])
    return fails


def write_papers(idea: dict, plan: dict, cfg: Config) -> dict[str, str]:
    """Cited papers first (as generate_papers); papers that do not depend on each other run in parallel."""
    by = {p["id"]: p for p in plan["papers"]}
    done: dict[str, str] = {}
    todo = list(by)

    def write(pid: str) -> str:
        cited = [{"title": by[c["to"]]["title"], "year": by[c["to"]]["year"], "how": c["how"],
                  "abstract": abstract_of(done[c["to"]])} for c in plan["cites"] if c["from"] == pid]
        md = ask_text(cfg, f"papers.{pid}", "baseline_paper", lambda t: check_paper(t, by[pid]["title"], cited, by[pid], plan["papers"]),
                      clean=papers_._clean, idea=idea["text"], plan=plan, paper_id=pid, cited=cited)
        return md.rstrip() + "\n\n" + papers_.NOTICE + "\n"

    while todo:
        ready = [p for p in todo if all(c["to"] in done for c in plan["cites"] if c["from"] == p)] or todo[:1]
        with ThreadPoolExecutor(max(1, cfg.workers)) as ex:
            for pid, md in zip(ready, ex.map(write, ready)):
                done[pid] = md
        todo = [p for p in todo if p not in done]
    return {p: done[p] for p in by}


# ---------------------------------------------------------------- run

def generate_baseline(idea: dict, cfg: Config) -> dict:
    t0 = time.time()
    priv = cfg.out / "private"
    state: dict = {"stage": None, "artifacts": {}}

    def run(name: str, inputs: dict, make: Callable[[], Any]) -> Any:
        state["stage"] = name
        out = cached(cfg, name, inputs, make, prompts=STAGE_PROMPTS[name])
        state["artifacts"][name] = f"private/stages/{name}.json"
        return out

    try:
        G._save(priv / "idea.json", idea)
        plan = run("plan", {"idea": idea, "n_papers": cfg.n_papers}, lambda: make_plan(idea, cfg))
        study = stub_study(plan, idea)
        texts = run("papers", {"idea": idea, "plan": plan}, lambda: write_papers(idea, plan, cfg))
        G._save(cfg.out / "private" / "plan.json", plan)          # the baseline's own plan; the world pipeline has none
        cands, gold, val, sel, ledger = G._question_first(run, texts, study, {}, cfg)
        state["stage"] = "write"
        m = G._write_outputs(idea, cfg, t0, study, {}, texts, ledger, cands, gold, val, sel)
    except Exception as e:
        m = {**G._base_manifest(idea, cfg, t0, "failed"), "pipeline": PIPELINE, "failed_stage": state["stage"],
             "error": f"{type(e).__name__}: {e}", "events": cfg.events, "artifacts": state["artifacts"]}
        if isinstance(e, StageError) and e.details is not None:
            G._save(priv / "failure_details.json", e.details)
        G._save(priv / "manifest.json", m)
        G._save(priv / "calls_log.json", cfg.log)
        raise
    m = {"pipeline": PIPELINE, **m}
    G._save(priv / "manifest.json", m)
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--papers", type=int, default=3)
    ap.add_argument("--questions", type=int, default=20)
    ap.add_argument("--candidates", type=int, default=28)
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--total-budget", type=int, default=None)
    ap.add_argument("--budgets", default="{}")
    ap.add_argument("--plan-only", action="store_true", help="only the plan call (prompt smoke test)")
    a = ap.parse_args()
    cfg = Config(out=Path(a.out), n_papers=a.papers, n_questions=a.questions, n_candidates=a.candidates,
                 workers=a.workers, budgets=json.loads(a.budgets), total_budget=a.total_budget)
    idea = {"text": a.idea, "options": {}}
    if a.plan_only:
        from paperfactory.kgbench.llm import usage_totals
        print(json.dumps({"plan": make_plan(idea, cfg), "usage": usage_totals(cfg.log)}, indent=1))
        return
    m = generate_baseline(idea, cfg)
    print(json.dumps({k: m[k] for k in ("pipeline", "status", "seconds", "calls", "usage_by_stage", "counts", "reuse")}, indent=1))


if __name__ == "__main__":
    main()
