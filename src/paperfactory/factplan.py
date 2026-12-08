"""The fact planner's output -> the section writer's input (code only, deterministic per seed).

Input (runs/<plan>/, made by `paperfactory plan-facts`): world.json and plans/P<n>.json in `fact-plan-1`
({paper, type, donor, cites, questions, facts: [{id, kind, role, difficulty?, aliases?, relative_to?, quotes?}]}).
Output (`prepare`): the writer's input dict as `run.load` gives it, plus `levels`:
- world: a copy with each paper's title, authors made by code (the planner leaves placeholders);
- plans/<P>: IR plans (formats/plan.schema.json) on the paper's donor form card, 6 pages;
- tables/<T>: result tables grouped by measure (rows: systems and their varying settings; columns: datasets), a
  setup table from the settings sheet, a statistics table for count facts kept out of the text;
- settings/<P>: settings sheets from the paper's own facts;
- levels: {paper: {fact: {level, aliases, relative_to}}} for the question facts.

Where each fact of a paper goes (difficulty levels, docs/design/paper-generation-plan.md):
  D1        one sentence in the results section (all names, the value slot) and its table cell
  D2        its table cell only; the text never writes its slot
  D3        its table cell only, in a row that names neither its dataset (a column header) nor its setting (the
            caption, or the column header when the setting varies inside the table)
  D4        one sentence with the difference slot {R5.diff} (code computes it from `relative_to`); no table cell
  prior     a sentence in related work that cites the paper it quotes
  test      a sentence in the results section (names, verdict, the p slot if any)
  count     a sentence (study counts in the setup section, others in results); at D2/D3 a statistics-table row
  other     (distractors, background) table cells
"""
from __future__ import annotations

import json
import random
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from paperfactory import ir, outline
from paperfactory.quant import number_text
from paperfactory.text import numbers_in

PAGES = 6
MAX_RESULT_TABLES = 4
SUBJECT_ORDER = {"baseline": 0, "run": 1, "condition": 1, "method": 2}
FIRST = ["Lena", "Tobias", "Mira", "Jonas", "Ilka", "Henrik", "Clara", "Niklas", "Anouk", "Felix", "Greta", "Malte",
         "Sanna", "Ruben", "Ines", "Konrad"]
LAST = ["Vellmar", "Ostrander", "Kessling", "Brandauer", "Thielke", "Mernau", "Ravensted", "Wolkert", "Haldmann",
        "Steinfurt", "Lindqvist", "Arndtsen", "Pohlmeyer", "Quast", "Ebersold", "Fahrnau"]


def is_fact_plan(src: Path) -> bool:
    ps = sorted((src / "plans").glob("*.json"))
    return bool(ps) and json.loads(ps[0].read_text(encoding="utf-8")).get("format") == "fact-plan-1"


def _rng(seed: int, *key: str) -> random.Random:
    return random.Random(f"{seed}:" + ":".join(key))


def paper_facts(world: dict[str, Any], pid: str) -> list[dict[str, Any]]:
    return [f for f in world["facts"] if f["kind"] in ("result", "count", "test", "collection")
            and outline.fact_paper(world, f) == pid]


def human(key: str) -> str:
    return key.replace("_", " ")


def setting_words(setting: dict[str, Any] | None) -> str:
    return ", ".join(f"{human(k)} {v}" for k, v in sorted((setting or {}).items()))


def setting_strings(setting: dict[str, Any] | None) -> list[str]:
    """How a setting's values may be printed (for the D3 check): '1000', '1,000', 'test'."""
    out = []
    for v in (setting or {}).values():
        out.append(str(v))
        if isinstance(v, int) and abs(v) >= 1000:
            out.append(f"{v:,}")
    return out


def paper_numbers(world: dict[str, Any], pid: str) -> set[str]:
    """Numbers a paper may print outside slots besides the settings sheet's: its facts' setting values (training
    queries 1000, model size 770M) and a campaign's number of teams."""
    out: set[str] = set()
    for f in paper_facts(world, pid):
        for v in (f.get("setting") or {}).values():
            out |= {n for _, _, n in numbers_in(str(v))}
        if f["kind"] == "count" and (f.get("basis") or {}).get("teams"):
            out.add(str(f["basis"]["teams"]))
    return out


def diff_text(world: dict[str, Any], f: dict[str, Any]) -> str:
    """Printed |value(relative_to) - value(f)| at the facts' decimals."""
    o = ir.facts_by_id(world)[f["relative_to"]]
    d = max(ir.decimals(f) or 0, ir.decimals(o) or 0)
    return number_text(float(abs(Decimal(str(o["value"])) - Decimal(str(f["value"])))), d)


def extra_slots(world: dict[str, Any], levels: dict[str, dict[str, Any]]) -> dict[str, str]:
    by = ir.facts_by_id(world)
    return {f"{fid}.diff": diff_text(world, by[fid]) for fid, lv in levels.items()
            if lv.get("level") == "D4" and lv.get("relative_to") and by[fid]["kind"] == "result"}


def levels_of(fplan: dict[str, Any], world: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by = ir.facts_by_id(world)
    out = {}
    for pf in fplan["facts"]:
        wf = by.get(pf["id"], {})
        lv = pf.get("difficulty") or wf.get("difficulty")
        if lv:
            out[pf["id"]] = {"level": lv, "aliases": pf.get("aliases") or wf.get("aliases") or [],
                             "relative_to": pf.get("relative_to") or wf.get("relative_to")}
    return out


# ------------------------------------------------------------------ settings sheet
def settings_sheet(world: dict[str, Any], pid: str, type_: str, seed: int) -> dict[str, Any]:
    facts = paper_facts(world, pid)
    res = [f for f in facts if f["kind"] == "result"]
    r = _rng(seed, pid, "sheet")
    tests = [world["entities"][f["test"]]["name"] for f in facts if f["kind"] == "test"]
    alphas = [f["alpha"] for f in facts if f["kind"] == "test"]
    ds = list(dict.fromkeys(f["dataset"] for f in res if f.get("dataset")))
    for f in facts:
        b = (f.get("basis") or {}).get("result")
        if b and ir.facts_by_id(world).get(b, {}).get("dataset"):
            ds.append(ir.facts_by_id(world)[b]["dataset"])
    ds += [f["of"] for f in facts if f["kind"] == "count" and f.get("group") == "collection"
           and world["entities"].get(f.get("of") or "", {}).get("kind") == "dataset"]   # a collection paper's own dataset
    ms = list(dict.fromkeys(f["measure"] for f in res))
    depths = sorted({int(v) for f in res for k, v in (f.get("setting") or {}).items()
                     if "depth" in k and isinstance(v, int)})
    study = world["studies"][world["papers"][pid]["studies"][0]] if world["papers"][pid].get("studies") else {}
    runs = study.get("runs") if (study.get("runs") or 0) > 1 else None
    ranking = type_ in ("method", "comparison", "notebook")
    return {"format": "settings-1", "paper": pid,
            "significance_test": tests[0] if tests else (r.choice(["paired t-test", "paired t-test",
                                                                   "Wilcoxon signed-rank test"]) if ranking else None),
            "alpha": alphas[0] if alphas else (0.05 if ranking else None),
            "correction": r.choice(["Bonferroni", None, "Holm"]) if ranking else None,
            "encoder": r.choice(["MiniLM", "ELECTRA", "DeBERTa", "T5"]) if type_ == "method" else None,
            "first_stage": "BM25" if ranking else None,
            "datasets": list(dict.fromkeys(ds)), "measures": ms,
            "depths": depths or ([100] if ranking else []), "runs": runs,
            "hardware": r.choice(["one NVIDIA A100 GPU", "four NVIDIA A40 GPUs", "one NVIDIA H100 GPU"])
            if type_ in ("method", "comparison") else None,
            "ablations": [f"without {f['without']}" for f in res if f.get("without")]}


# ------------------------------------------------------------------ tables
def _subject_label(world: dict[str, Any], f: dict[str, Any]) -> str:
    who = ir.name(world, ir.subject(f) or "")
    return who + (f" without {f['without']}" if f.get("without") else "")


def result_tables(world: dict[str, Any], pid: str, facts: list[dict[str, Any]], levels: dict[str, dict[str, Any]],
                  sheet: dict[str, Any], start: int) -> list[dict[str, Any]]:
    """Group the table-bound results by measure, merge groups of fewer than 3 cells into the largest, and lay each
    group out as rows (system, ablation, varying settings) x columns (measure if several, dataset, settings that
    must stay out of a D3 row)."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for f in facts:
        groups.setdefault(f["measure"], []).append(f)
    order = sorted(groups, key=lambda m: -len(groups[m]))
    while len(order) > 1 and (len(groups[order[-1]]) < 3 or len(order) > MAX_RESULT_TABLES):
        small = order.pop()
        groups[order[0]] += groups.pop(small)
    out = []
    for i, m in enumerate(order):
        out.append(_layout(world, pid, groups[m], levels, sheet, f"T{start + i}"))
    return out


def _layout(world: dict[str, Any], pid: str, fs: list[dict[str, Any]], levels: dict[str, dict[str, Any]],
            sheet: dict[str, Any], tid: str) -> dict[str, Any]:
    keys = sorted({k for f in fs for k in (f.get("setting") or {})})
    const = {k: fs[0]["setting"][k] for k in keys
             if all(k in (f.get("setting") or {}) and f["setting"][k] == fs[0]["setting"][k] for f in fs)}
    varying = [k for k in keys if k not in const]
    d3 = [f for f in fs if levels.get(f["id"], {}).get("level") == "D3"]
    col_keys = [k for k in varying if any(k in (f.get("setting") or {}) for f in d3)]
    row_keys = [k for k in varying if k not in col_keys]
    measures = list(dict.fromkeys(f["measure"] for f in fs))
    sv = lambda f, ks: tuple((k, (f.get("setting") or {}).get(k)) for k in ks)  # noqa: E731

    def col_key(f: dict[str, Any]) -> tuple[Any, ...]:
        return (f["measure"], f.get("dataset"), sv(f, col_keys))

    def row_key(f: dict[str, Any]) -> tuple[Any, ...]:
        s = ir.subject(f) or ""
        kind = world["entities"].get(s, {}).get("kind", "")
        return (SUBJECT_ORDER.get(kind, 1), ir.name(world, s), f.get("without") or "",
                tuple((k, str(v)) for k, v in sv(f, row_keys)))
    cols = sorted(dict.fromkeys(col_key(f) for f in fs),
                  key=lambda c: (measures.index(c[0]), ir.name(world, c[1] or ""), [str(v) for _, v in c[2]]))
    rows = sorted(dict.fromkeys(row_key(f) for f in fs))
    cell: dict[tuple[Any, Any], dict[str, Any]] = {}
    for f in fs:
        k = (row_key(f), col_key(f))
        if k in cell:
            raise ValueError(f"{pid}: {f['id']} and {cell[k]['id']} fall into one table cell (same system, dataset, "
                             "measure and setting); the planner should give one of them another setting")
        cell[k] = f

    def head(c: tuple[Any, ...]) -> str:
        m, d, s = c
        h = (ir.name(world, m) + " " if len(measures) > 1 else "") + ir.name(world, d or "")
        extra = ", ".join(f"{human(k)} {v}" for k, v in s if v is not None)
        return h + (f" ({extra})" if extra else "")

    def label(r: tuple[Any, ...]) -> str:
        _, who, without, s = r
        extra = ", ".join(f"{human(k)} {v}" for k, v in s if v != "None")
        return who + (f" without {without}" if without else "") + (f" ({extra})" if extra else "")
    body, bold = [], []
    for ri, r in enumerate(rows):
        row: list[dict[str, Any]] = [{"text": label(r)}]
        for c in cols:
            f = cell.get((r, c))
            row.append({"text": "–"} if f is None else
                       {"fact": f["id"], "field": "value_sd" if f.get("spread") else "value"})
        body.append(row)
    for ci, c in enumerate(cols):
        vals = [(ri, cell[(r, c)]) for ri, r in enumerate(rows) if (r, c) in cell]
        if len(vals) >= 2:
            lower = (world["entities"].get(c[0], {}).get("fields") or {}).get("better") == "lower"
            best = (min if lower else max)(vals, key=lambda x: x[1]["value"])
            bold.append([best[0], ci + 1])
    mnames = " and ".join(ir.name(world, m) for m in measures)
    dnames = ", ".join(dict.fromkeys(ir.name(world, c[1] or "") for c in cols))
    cap = f"{mnames} on {dnames}"
    if const:
        cap += f" ({setting_words(const)})"
    cap += "."
    if any(f.get("spread") for f in fs) and sheet.get("runs"):
        cap += f" Mean ± standard deviation over {sheet['runs']} runs."
    return {"format": "table-1", "id": tid, "paper": pid,
            "catalogue": "M2" if any(f.get("without") for f in fs) else "M1", "caption": cap,
            "columns": [{"name": "System", "align": "left"}] + [{"name": head(c), "align": "right"} for c in cols],
            "rows": body, "notes": "Best value per column in bold." if bold else None, "bold": bold}


def setup_table(world: dict[str, Any], pid: str, sheet: dict[str, Any], tid: str) -> dict[str, Any] | None:
    rows = []
    for label, v in (("First-stage retrieval", sheet.get("first_stage")), ("Encoder", sheet.get("encoder")),
                     ("Candidates re-ranked per query", ", ".join(map(str, sheet.get("depths") or [])) or None),
                     ("Runs per configuration", sheet.get("runs")), ("Hardware", sheet.get("hardware")),
                     ("Significance test", f"{sheet['significance_test']} (alpha {sheet['alpha']:g})"
                      + (f", {sheet['correction']} correction" if sheet.get("correction") else "")
                      if sheet.get("significance_test") else None)):
        if v:
            rows.append([{"text": label}, {"text": str(v)}])
    if len(rows) < 2:
        return None
    return {"format": "table-1", "id": tid, "paper": pid, "catalogue": "M4",
            "caption": "Experimental setup shared by all runs unless stated otherwise.",
            "columns": [{"name": "Component", "align": "left"}, {"name": "Setting", "align": "left"}],
            "rows": rows, "notes": None, "bold": []}


def stats_table(world: dict[str, Any], pid: str, counts: list[dict[str, Any]], tid: str) -> dict[str, Any]:
    rows = []
    for f in counts:
        of = f" of {ir.name(world, f['of'])}" if f.get("of") else ""
        st = f" ({setting_words(f.get('setting'))})" if f.get("setting") else ""
        rows.append([{"text": f"{human(f['field']).capitalize()}{of}{st}"}, {"fact": f["id"], "field": "value"}])
    return {"format": "table-1", "id": tid, "paper": pid, "catalogue": "C1",
            "caption": "Statistics of the study." if any(f["group"] == "study" for f in counts)
            else "Statistics of the campaign and the collection.",
            "columns": [{"name": "Statistic", "align": "left"}, {"name": "Value", "align": "right"}],
            "rows": rows, "notes": None, "bold": []}


# ------------------------------------------------------------------ title, brief, references
def _names_of(world: dict[str, Any], fs: list[dict[str, Any]], kinds: tuple[str, ...]) -> list[str]:
    return list(dict.fromkeys(ir.name(world, s) for f in fs if f["kind"] == "result"
                              for k, s in f["about"].items() if k in kinds))


def title_and_brief(world: dict[str, Any], pid: str, type_: str, seed: int) -> tuple[str, str]:
    fs = [f for f in paper_facts(world, pid) if f.get("role") != "prior"]
    res = [f for f in fs if f["kind"] == "result"]
    methods = _names_of(world, res, ("method",))
    bases = _names_of(world, res, ("baseline",))
    runs = _names_of(world, res, ("run",))
    conds = _names_of(world, res, ("condition",))
    ds = list(dict.fromkeys(ir.name(world, f["dataset"]) for f in res if f.get("dataset")))
    ms = list(dict.fromkeys(ir.name(world, f["measure"]) for f in res))
    r = _rng(seed, pid, "title")
    def lst(xs: list[str], none: str = "the systems") -> str:
        return ", ".join(xs[:-1]) + (" and " if len(xs) > 1 else "") + xs[-1] if xs else none
    settings = sorted({human(k) for f in res for k in (f.get("setting") or {})})
    if type_ == "method":
        m = methods[0] if methods else "The proposed model"
        title = (f"{m}: " if methods else "") + r.choice(["Effective Neural Re-Ranking for Passage Retrieval",
                                     "Learning to Rank Passages with Less Supervision",
                                     "A Data-Efficient Ranking Model for Question Answering Retrieval"])
        brief = (f"{m} is a new neural ranking model proposed in this work. It is compared with {lst(bases, 'strong baselines')} "
                 f"on {lst(ds, 'standard collections')}, measured with {lst(ms, 'standard measures')}"
                 + (f"; the experiments vary {lst(settings)}" if settings else "") + f". Main claim: {m} ranks "
                 "relevant passages higher than the compared baselines while staying simple to train.")
    elif type_ == "comparison":
        systems = methods + bases
        title = r.choice(["An Empirical Comparison of Neural Retrieval Systems under Default and Tuned Settings",
                          "How Robust Are Retrieval Models? A Reproducible Comparison",
                          "Comparing Retrieval Systems Across Collections: Defaults Matter"])
        brief = (f"An empirical comparison of existing retrieval systems ({lst(systems)}) on {lst(ds, 'several collections')}, measured with "
                 f"{lst(ms, 'standard measures')}" + (f"; the comparison varies {lst(settings)}" if settings else "") +
                 ". No new method is proposed; the paper reports where the systems differ and why.")
    elif type_ == "notebook":
        task = ds[0] if ds else "the shared task"
        run_ids = {s for f in res for k, s in f["about"].items() if k == "run"}
        teams = sorted({ir.name(world, t) for rid in run_ids
                        if (t := (world["entities"].get(rid, {}).get("fields") or {}).get("team"))})
        team = teams[0] if teams else None
        title = (f"Team {team} at the {task} Shared Task: " if team else f"Notebook for the {task} Shared Task: ") + \
            r.choice(["Re-Ranking Runs with Neural Models", "Our Submitted Runs and What We Learned"])
        brief = (f"A shared-task notebook{f' by team {team}' if team else ''}: the team describes its system and its "
                 f"submitted runs ({lst(runs)}) for "
                 f"{task}, compares them with the organisers' baseline ({lst(bases, 'BM25')}), measured with "
                 f"{lst(ms, 'the official measure')}, and reports its place in the campaign.")
    elif type_ == "user_study":
        title = r.choice(["Do Users Benefit? A User Study of Search Interfaces",
                          "A Controlled User Study of Result Presentation"])
        brief = (f"A user study comparing "
                 f"{'the conditions ' + lst(conds) if conds else 'two interface conditions'} on "
                 f"{'the tasks ' + lst(ds) if ds else 'realistic search tasks'}, measured with {lst(ms, 'task outcomes')}. Participants, exclusions and groups are reported in the study design.")
    else:
        title = r.choice(["A New Test Collection for Passage Retrieval", "Building a Reusable Test Collection"])
        brief = (f"A new test collection ({lst(ds, 'passages and queries')}) with its construction and statistics, and baseline results "
                 f"({lst(methods + bases, 'standard rankers')}) measured with {lst(ms, 'standard measures')}.")
    return title, brief


def authors(pid: str, seed: int) -> list[str]:
    r = _rng(seed, pid, "authors")
    return [f"{a} {b}" for a, b in zip(r.sample(FIRST, 3), r.sample(LAST, 3))]


def references(world: dict[str, Any], pid: str, pool: dict[str, dict[str, Any]], seed: int, n: int = 6) -> list[str]:
    top = sorted((r for r in pool.values() if r.get("cited_by", 0) >= 5), key=lambda r: (-r["cited_by"], r["id"]))
    r = _rng(seed, pid, "refs")
    picks = sorted(r.sample([x["id"] for x in top], min(n, len(top))))
    return list(world["papers"][pid].get("cites", [])) + picks


def dedupe(facts: list[dict[str, Any]], levels: dict[str, dict[str, Any]]
           ) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Two results of one paper with the same (system, dataset, measure, setting, ablation) and the same value are
    one statement: keep the question fact (else the first) and drop the other (reported; a planner problem)."""
    keep: dict[str, dict[str, Any]] = {}
    out, dropped = [], []
    for f in facts:
        if f["kind"] != "result" or f.get("role") == "prior":
            out.append(f)
            continue
        k = json.dumps([f["about"], f.get("dataset"), f["measure"], f.get("setting") or {}, f.get("without")],
                       sort_keys=True)
        g = keep.get(k)
        if g is None:
            keep[k] = f
            out.append(f)
        elif Decimal(str(g["value"])) == Decimal(str(f["value"])):
            if f["id"] in levels and g["id"] not in levels:
                out[out.index(g)] = f
                keep[k] = f
                g, f = f, g
            dropped.append({"fact": f["id"], "same_as": g["id"]})
        else:
            out.append(f)
    return out, dropped


# ------------------------------------------------------------------ plan
def _first(secs: list[dict[str, Any]], *kinds: str) -> dict[str, Any] | None:
    for k in kinds:
        for s in secs:
            if s["kind"] == k:
                return s
    return None


def _placement(fid: str, form: str, questions: list[str], table: str | None = None) -> dict[str, Any]:
    p = {"fact": fid, "form": form, "level": "explicit", "questions": questions}
    if table:
        p["table"] = table
    return p


def build_paper(world: dict[str, Any], fplan: dict[str, Any], card: dict[str, Any], pool: dict[str, dict[str, Any]],
                seed: int, first_table: int = 1
                ) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """-> (IR plan, table specs, settings sheet, {levels, meta}) of one paper. Table ids start at T<first_table>
    (ids are unique across the papers of a world; each paper prints its own Table 1, 2, ...)."""
    pid, type_ = fplan["paper"], fplan["type"]
    levels = levels_of(fplan, world)
    lv = lambda f: levels.get(f["id"], {}).get("level")  # noqa: E731
    facts, dropped = dedupe(paper_facts(world, pid), levels)
    sheet = settings_sheet(world, pid, type_, seed)
    in_text, in_table, counts_table = [], [], []
    for f in facts:
        if f["kind"] == "result":
            if f.get("role") == "prior":
                in_text.append(("prior", f))
            elif lv(f) == "D4" and f.get("relative_to"):
                in_text.append(("results", f))
            else:
                in_table.append(f)
                if lv(f) == "D1":
                    in_text.append(("results", f))
        elif f["kind"] == "test":
            in_text.append(("results", f))
        elif f["kind"] in ("count", "collection"):
            if lv(f) in ("D2", "D3"):
                counts_table.append(f)
            else:
                in_text.append(("setup" if f.get("group") == "study" or f["kind"] == "collection" else "results", f))
    specs = result_tables(world, pid, in_table, levels, sheet, first_table) if in_table else []
    if counts_table:
        specs.append(stats_table(world, pid, counts_table, f"T{first_table + len(specs)}"))
    st = setup_table(world, pid, sheet, f"T{first_table + len(specs)}") if type_ != "user_study" else None
    secs = outline.sections(card, PAGES)
    res_sec = _first(secs, "results", "analysis", "method") or secs[-1]
    setup_sec = _first(secs, "setup", "collection", "method") or res_sec
    rel_sec = _first(secs, "related", "intro") or res_sec
    talk_sec = next((s for s in secs if s["kind"] in ("analysis", "discussion") and s is not res_sec), None)
    where = {"results": res_sec, "setup": setup_sec, "prior": rel_sec}
    for s in secs:
        s.update(paragraphs=[{"id": s["name"], "placements": []}], tables=[], discusses=[])
    for place, f in in_text:
        where[place]["paragraphs"][0]["placements"].append(_placement(f["id"], "sentence", f.get("questions", [])))
    for t in specs:
        res_sec["tables"].append(t["id"])
        for row in t["rows"]:
            for c in row:
                if "fact" in c:
                    f = ir.facts_by_id(world)[c["fact"]]
                    res_sec["paragraphs"][0]["placements"].append(
                        _placement(f["id"], "table", f.get("questions", []), t["id"]))
    if st:
        specs.append(st)
        setup_sec["tables"].append(st["id"])
    if talk_sec and specs and specs[0]["catalogue"] != "M4":
        talk_sec["discusses"].append(specs[0]["id"])
    title, brief = title_and_brief(world, pid, type_, seed)
    names = lambda ks: sorted({ir.name(world, s) for f in facts if f["kind"] == "result"  # noqa: E731
                               for k, s in f["about"].items() if k in ks})
    setting_text = sorted({setting_words({k: v}) for f in facts for k, v in (f.get("setting") or {}).items()})
    d3 = [f for f in facts if lv(f) == "D3"]
    setup_sec["task"] = (
        "Describe the datasets (" + ", ".join(ir.name(world, d) for d in sheet["datasets"]) + "), the measures ("
        + ", ".join(ir.name(world, m) for m in sheet["measures"]) + ") and the compared systems ("
        + ", ".join(names(("method", "baseline", "run", "condition"))) + ")"
        + (". State in words the experimental settings the tables use: " + "; ".join(setting_text)
           if setting_text else "")
        + ". Give no result values here." + (" Make clear which split or configuration the result tables report, "
                                              "since the table rows do not repeat it." if d3 else ""))
    res_sec["task"] = ("Discuss every table placed here: which system is best per column and where the gaps are. "
                       "Values listed as table-only stay in the tables; describe them in words.")
    if type_ == "comparison":
        m = _first(secs, "method")
        if m and m is not setup_sec:
            m["task"] = "Describe each compared system (" + ", ".join(names(("method", "baseline"))) + \
                        "). The paper proposes no new method."
    if type_ == "notebook":
        ms = [s for s in secs if s["kind"] == "method"]
        if len(ms) > 1 and ms[1] is not setup_sec:
            ms[1]["task"] = "Describe each submitted run (" + ", ".join(names(("run",))) + ") in words."
    ws = world["papers"][pid]
    refs = references(world, pid, pool, seed)
    plan = {"format": "paperfactory.plan/1", "paper": pid, "type": type_, "donor": card["id"], "pages": PAGES,
            "brief": brief, "tables": [t["id"] for t in specs], "equations": min(card.get("equations", 0), 2),
            "algorithm": bool(card.get("algorithm")), "references": refs, "sections": secs, "author_claims": []}
    meta = {"title": title, "authors": authors(pid, seed), "venue": ws["venue"], "year": ws["year"],
            "dropped": dropped}
    return plan, {t["id"]: t for t in specs}, sheet, {"levels": levels, "meta": meta}


GENERIC_WORDS = {"introduction", "related", "work", "background", "method", "methods", "methodology", "approach",
                 "our", "the", "and", "of", "experimental", "experiments", "experiment", "setup", "set-up", "evaluation",
                 "empirical", "results", "result", "discussion", "conclusion", "conclusions", "analysis", "limitations",
                 "future", "outlook", "summary", "data", "dataset", "datasets", "collection", "collections", "test",
                 "measures", "metrics", "study", "design", "participants", "procedure", "system", "systems",
                 "description", "submitted", "runs", "comparison", "compared", "further", "findings", "error",
                 "implementation", "details", "overview", "task", "baselines", "preliminaries", "where", "differ",
                 "user", "conditions", "lessons", "learned", "construction", "statistics", "judgments", "corpus", "main", "ethics", "ethical", "considerations",
                 "statement", "efficiency", "effectiveness", "intrinsic", "extrinsic", "annotation", "ablation",
                 "quantitative", "qualitative", "case", "studies", "on", "a", "in", "for", "with", "to"}
KIND_TITLE = {"intro": "Introduction", "related": "Related Work", "method": "Approach", "setup": "Experimental Setup",
              "results": "Results", "discussion": "Discussion", "limitations": "Limitations", "conclusion": "Conclusion",
              "collection": "Collection Construction", "analysis": "Analysis", "other": "Further Details"}


def generic_card(card: dict[str, Any]) -> dict[str, Any]:
    """A real donor's section titles can name the donor's own method ("Sparse Asymmetric Attention Using
    Cross-Encoders"); such a title becomes the kind's generic title, so only the donor's form is borrowed."""
    out = json.loads(json.dumps(card))
    for s in out["sections"]:
        words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]*", s["title"])}
        if not words <= GENERIC_WORDS:
            s["title"] = KIND_TITLE.get(s["kind"], "Further Details")
    return out


def prepare(inp: dict[str, Any], seed: int = 7) -> dict[str, Any]:
    """inp: run.load's dict with the planner's world and raw fact plans. Returns it with IR plans, table specs,
    settings sheets, `levels` per paper and a world copy with titles and authors. Every paper is prepared (in id
    order), so table ids do not depend on which papers are written."""
    world = json.loads(json.dumps(inp["world"]))
    fplans = inp["plans"]
    inp = dict(inp, forms={k: generic_card(c) for k, c in inp["forms"].items()})
    out_plans, sheets, tabs, levels, dropped = {}, {}, {}, {}, {}
    for pid in sorted(fplans, key=lambda p: int(p[1:])):
        fp = fplans[pid]
        card = inp["forms"].get(fp["donor"])
        if card is None:
            raise SystemExit(f"plan {pid}: no form card {fp['donor']}")
        plan, specs, sheet, more = build_paper(world, fp, card, inp["pool"], seed, len(tabs) + 1)
        world["papers"][pid].update(title=more["meta"]["title"], authors=more["meta"]["authors"])
        out_plans[pid], sheets[pid], levels[pid] = plan, sheet, more["levels"]
        if more["meta"]["dropped"]:
            dropped[pid] = more["meta"]["dropped"]
        tabs.update(specs)
    return dict(inp, world=world, plans=out_plans, settings=sheets, tables=tabs, levels=levels, fact_plans=fplans,
                dropped=dropped)
