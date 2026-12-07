"""The section writer, in PaperOrchestra's step order with code doing every exact part (7 Dec 2026):

1. Outline: code (outline.py; the plan follows one donor's form card).
2. Sections: one writer call per section, around fact markers ⟦R3⟧...⟦/R3⟧ and number slots {R3}; the call sees the
   settings sheet, every table the section places or discusses (cells as slot tokens), the paper's reference list,
   real Webis paragraphs as style examples and the sections written so far. Code checks the reply
   (checks.section); a failed reply gets at most `max_repairs` repair calls with only its failed checks.
3. Polish: one call per passed section; undone if any marker, slot, citation or table token changes, or if the
   polished text fails a check the draft passed.
4. Paper checks (repeated fact wording across sections, cross-references); a failing section gets one more repair.
5. Code fills tables, numbers and citations, removes the markers and records positions (assemble.py), then checks
   the final text (leftover tokens, gaps, real published values, positions) and validates paper.schema.json.

Writers: `FakeWriter` (deterministic, no model; follows every rule) and `HaikuWriter` (claude-haiku-5-5 through the
Claude gateway, modelcall; every call cached and recorded with model id, prompt hash and tokens)."""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any, Protocol

from paperfactory import assemble, checks, factplan, formats, ir, outline, tables as tables_
from paperfactory.checkstep import plan_sha256
from paperfactory.text import canon

PROMPTS = Path(__file__).resolve().parent / "prompts"
SECTION_PROMPT, POLISH_PROMPT = "section_v2.md", "polish_v1.md"
RANK_WORDS = ["rank", "ranks", "ranked", "place", "placed", "position"]
TOKENS = re.compile("|".join(r.pattern for r in (checks.OPEN, checks.CLOSE, checks.SLOT, checks.CITE, checks.TABTOK)))


# ------------------------------------------------------------------ inputs of one section
def _names(world: dict[str, Any], eid: str) -> list[str]:
    e = world["entities"].get(eid)
    return [e["name"], *e.get("aliases", [])] if e else []


def _paper_facts(world: dict[str, Any], pid: str) -> list[dict[str, Any]]:
    return [f for f in world["facts"] if f["kind"] in ("result", "collection", "count")
            and outline.fact_paper(world, f) == pid]


def _sheet_strings(sheet: dict[str, Any]) -> list[str]:
    return [v for k in ("significance_test", "correction", "encoder", "first_stage", "hardware")
            if isinstance(v := sheet.get(k), str)] + list(sheet.get("ablations", []))


def sentence_facts(sec: dict[str, Any]) -> list[str]:
    """The facts a section states in sentences (its markers); table placements are filled by code."""
    return [p["fact"] for para in sec["paragraphs"] for p in para["placements"] if p.get("form", "sentence") ==
            "sentence"]


def table_only(world: dict[str, Any], levels: dict[str, dict[str, Any]]) -> set[str]:
    """Slots the text may never write: D2 and D3 values (and spreads) stay in their tables, a D4 fact's own value
    and spread appear nowhere (only its difference slot)."""
    fx = ir.facts_by_id(world)
    return {sid for fid, lv in levels.items() if lv.get("level") in ("D2", "D3", "D4") and fid in fx
            for sid in ir.slots_of(fx[fid])}


def _alias_names(world: dict[str, Any], eid: str, lv: dict[str, Any] | None) -> list[str]:
    return list(dict.fromkeys(_names(world, eid) + list((lv or {}).get("aliases", []))))


def name_groups(f: dict[str, Any], world: dict[str, Any], lv: dict[str, Any] | None) -> list[list[str]]:
    """Name groups a fact's sentence must hold (one name of each): D1 result: system, dataset, measure; D4: both
    systems and the measure; prior: system and dataset; count: what it counts and its field word; test: the test
    and both systems."""
    fx = ir.facts_by_id(world)
    level = (lv or {}).get("level")
    if f["kind"] == "result":
        who = _alias_names(world, ir.subject(f) or "", lv)
        if level == "D4" and (lv or {}).get("relative_to"):
            o = fx[lv["relative_to"]]
            return [who, _alias_names(world, ir.subject(o) or "", None), _names(world, f["measure"])]
        if f.get("role") == "prior":
            return [who, _names(world, f.get("dataset", ""))]
        return [who, _names(world, f.get("dataset", "")), _names(world, f["measure"])]
    if f["kind"] == "count":
        g = [_names(world, f["of"])] if f.get("of") else []
        field = factplan.human(f["field"])
        g.append(RANK_WORDS if f["field"] == "rank" else [field, field + "s", field.rstrip("e") + "ed"])
        return g
    if f["kind"] == "test":
        a, b = (fx[x] for x in f["between"])
        return [_names(world, f["test"]), _names(world, ir.subject(a) or ""), _names(world, ir.subject(b) or ""),
                VERDICT[bool(f["significant"])]]
    return []


VERDICT = {True: ["significant", "significantly"],
           False: ["not significant", "not statistically significant", "no significant", "not significantly",
                   "insignificant", "no statistically significant"]}


def test_sides(f: dict[str, Any], world: dict[str, Any]) -> tuple[str, str]:
    """How a test names its two results: the systems, with their settings when the systems are the same."""
    fx = ir.facts_by_id(world)
    a, b = (fx[x] for x in f["between"])
    wa, wb = ir.name(world, ir.subject(a) or ""), ir.name(world, ir.subject(b) or "")
    if wa == wb:
        wa += f" ({factplan.setting_words(a.get('setting')) or 'base'})"
        wb += f" ({factplan.setting_words(b.get('setting')) or 'base'})"
    return wa, wb


def section_ctx(plan: dict[str, Any], sec: dict[str, Any], world: dict[str, Any], specs: dict[str, dict[str, Any]],
                sheet: dict[str, Any], vocab: dict[str, list[str]] | None = None,
                levels: dict[str, dict[str, Any]] | None = None) -> checks.Ctx:
    pid = plan["paper"]
    levels = levels or {}
    tnum = outline.table_numbers(plan)
    facts = sentence_facts(sec)
    fx = ir.facts_by_id(world)
    seen_ids = list(dict.fromkeys(sec.get("tables", []) + sec.get("discusses", [])))
    hidden = table_only(world, levels)
    extra = factplan.extra_slots(world, levels)
    value_slot: dict[str, str] = {}
    allowed = set()
    for f in facts:
        lv = levels.get(f, {})
        if lv.get("level") == "D4" and f + ".diff" in extra:
            value_slot[f] = f + ".diff"
            allowed.add(f + ".diff")
            continue
        own = ir.slots_of(fx[f])
        allowed |= set(own)
        if fx[f]["kind"] == "test":
            if own:
                value_slot[f] = next(iter(own))
        else:
            value_slot[f] = f
    labels: list[str] = list(sheet.get("ablations", []))
    table_text: list[str] = []
    for t in plan["tables"]:
        cells = [c for row in specs[t]["rows"] for c in row]
        table_text += [c["text"] for c in cells if "text" in c] + [col["name"] for col in specs[t]["columns"]]
        if t in seen_ids:
            for c in cells:
                if "fact" in c:
                    allowed |= set(ir.slots_of(fx[c["fact"]])) - hidden
    labels += table_text
    mine = _paper_facts(world, pid)
    labels += [f["without"] for f in mine if f.get("without")]
    models_ok = [x for x in (sheet.get("encoder"), sheet.get("first_stage")) if x] + table_text
    datasets_ok = list(table_text)
    for f in mine:
        if f["kind"] == "result":
            models_ok += _names(world, ir.subject(f) or "")
            datasets_ok += _names(world, f.get("dataset", ""))
        elif f["kind"] == "collection":
            datasets_ok += _names(world, f["entity"])
        elif f["kind"] == "count" and f.get("of"):
            models_ok += _names(world, f["of"])
    for d in sheet.get("datasets", []):
        datasets_ok += _names(world, d)
    ents = world["entities"].values()
    names = [n for e in ents for n in [e["name"], *e.get("aliases", [])]] + _sheet_strings(sheet)
    vocab = vocab or {}
    return checks.Ctx(
        paper=pid, section=sec["name"], kind=sec["kind"], facts=facts, value_slot=value_slot,
        allowed_slots=allowed, known_slots=set(ir.slots(world)) | set(extra), table_only=hidden,
        span_names={f: name_groups(fx[f], world, levels.get(f)) for f in facts if levels.get(f)
                    or fx[f].get("role") == "prior" or fx[f]["kind"] in ("count", "test")},
        placed={t: tnum[t] for t in sec.get("tables", [])}, seen={t: tnum[t] for t in seen_ids},
        references=set(plan["references"]), sheet=sheet, names=names + vocab.get("names", []),
        datasets_ok=datasets_ok, models_ok=models_ok, labels_ok=labels,
        sheet_numbers=tables_.sheet_values(sheet) | factplan.paper_numbers(world, pid),
        equations=plan["equations"] if sec["kind"] == _math_kind(plan) else 0,
        algorithm=plan["algorithm"] and sec["kind"] == _math_kind(plan),
        world_datasets=[n for e in ents if e["kind"] == "dataset" for n in [e["name"], *e.get("aliases", [])]]
        + vocab.get("datasets", []),
        world_models=[n for e in ents if e["kind"] in ("method", "baseline", "encoder")
                      for n in [e["name"], *e.get("aliases", [])]] + vocab.get("models", []))


def _math_kind(plan: dict[str, Any]) -> str | None:
    kinds = [s["kind"] for s in plan["sections"]]
    for k in ("method", "collection"):
        if k in kinds:
            return k
    return None


def _sheet_view(sheet: dict[str, Any], world: dict[str, Any]) -> dict[str, Any]:
    v = {k: sheet[k] for k in sheet if k not in ("format", "paper")}
    v["datasets"] = [ir.name(world, d) for d in sheet["datasets"]]
    v["measures"] = [ir.name(world, m) for m in sheet["measures"]]
    v["depths"] = {"candidates re-ranked or retrieved per query (not a pool depth)": sheet["depths"]}
    return v


def fact_entry(f: dict[str, Any], world: dict[str, Any], sheet: dict[str, Any], lv: dict[str, Any] | None,
               refs: list[str], stated: int) -> dict[str, Any]:
    """One fact of a section request: marker, plain statement with slot tokens, the level's instruction, the
    names it must hold, and three fixed sentence forms (the fake writer's)."""
    fx = ir.facts_by_id(world)
    level = (lv or {}).get("level")
    aliases = list((lv or {}).get("aliases") or [])
    e: dict[str, Any] = {"marker": f["id"], "level": level or "", "stated_before": stated, "aliases": aliases,
                         "must_name": [g[0] for g in name_groups(f, world, lv) if g]}
    if f["kind"] in ("result", "collection") and not (level == "D4" or f.get("role") == "prior"):
        e["statement"] = ir.statement(f, world, sheet.get("runs"))
        e["slots"] = sorted(ir.slots_of(f))
        e["parts"] = ({"who": ir.name(world, ir.subject(f) or ""), "measure": ir.name(world, f["measure"]),
                       "dataset": ir.name(world, f.get("dataset", "")), "setting": factplan.setting_words(
                           f.get("setting")), "without": f.get("without"), "sd": bool(f.get("spread"))}
                      if f["kind"] == "result" else
                      {"dataset": ir.name(world, f["entity"]), "field": f["field"], "unit": f.get("unit", "")})
        if level == "D1":
            e["instruction"] = ("plain (D1): ONE sentence that names " + ", ".join(e["must_name"]) +
                                f" and holds {{{f['id']}}}")
        return e
    if f["kind"] == "result" and f.get("role") == "prior":
        q = fx.get(f.get("quotes", ""), {})
        qp = outline.fact_paper(world, q) if q else None
        cite = f"{{CITE:{qp}}}" if qp in refs else ""
        who, m, d = ir.name(world, ir.subject(f) or ""), ir.name(world, f["measure"]), ir.name(world, f["dataset"])
        st = factplan.setting_words(f.get("setting"))
        v = "{" + f["id"] + "}"
        e["statement"] = (f"earlier work {cite} reports {who} at {m} = {v} on {d}" + (f" ({st})" if st else "")
                          + " (a quoted value, not this paper's own result)")
        e["slots"] = [f["id"]]
        e["instruction"] = ("quoted: attribute the value to the earlier work" + (f" with {cite} in the sentence"
                                                                                 if cite else "") +
                            "; it is not a result of this paper")
        src = f"earlier work {cite}" if cite else "earlier work"
        e["templates"] = [f"E{src[1:]} reports {who} at {m} of {v} on {d}" + (f" ({st})" if st else ""),
                          f"On {d}, {who} reached {m} of {v} in {src}",
                          f"For {who}, {src} gives {m} of {v} on {d}"]
        return e
    if f["kind"] == "result" and level == "D4":
        o = fx[lv["relative_to"]]
        who, other = ir.name(world, ir.subject(f) or ""), ir.name(world, ir.subject(o) or "")
        m, d = ir.name(world, f["measure"]), ir.name(world, f.get("dataset", ""))
        st = factplan.setting_words(f.get("setting"))
        up = o["value"] > f["value"]
        diff = "{" + f["id"] + ".diff}"
        hi, lo = (other, who) if up else (who, other)
        e["statement"] = (f"{hi} is higher than {lo} in {m} on {d}" + (f" ({st})" if st else "") +
                          f" by {diff} (the difference only)")
        e["slots"] = [f["id"] + ".diff"]
        e["instruction"] = (f"relative (D4): ONE sentence that names {who} and {other} and gives only the difference "
                            f"{diff}; never write {{{f['id']}}}, and do not write {other}'s value in this sentence")
        e["templates"] = [f"On {d}, {hi} scores {diff} higher than {lo} in {m}",
                          f"In {m} on {d}, the gap between {hi} and {lo} is {diff} in favour of {hi}",
                          f"{lo} trails {hi} by {diff} in {m} on {d}"]
        return e
    if f["kind"] == "count":
        of = ir.name(world, f["of"]) if f.get("of") else ""
        field = factplan.human(f["field"])
        v = "{" + f["id"] + "}"
        b = fx.get((f.get("basis") or {}).get("result", ""), {})
        d = ir.name(world, b["dataset"]) if b.get("dataset") else ""
        st = factplan.setting_words(f.get("setting"))
        unit = f" {f['unit']}" if f.get("unit") else ""
        if f["field"] == "rank":
            teams = (f.get("basis") or {}).get("teams")
            e["statement"] = (f"{of} is placed at rank {v} in the {d} campaign" +
                              (f" among {teams} teams" if teams else "") + " (write the rank as 'rank {N}', no "
                              "ordinal suffix)").replace("{N}", v)
            e["templates"] = [f"In the {d} campaign, {of} is placed at rank {v}",
                              f"Our run {of} reaches rank {v} of the {d} campaign",
                              f"The official ranking of the {d} campaign puts {of} at rank {v}"]
        else:
            e["statement"] = f"{f['group']} {field}" + (f" of {of}" if of else "") + (f" ({st})" if st else "") + \
                f" = {v}{unit}"
            e["templates"] = [f"The {field}" + (f" of {of}" if of else "") + f" is {v}{unit}",
                              f"We count {v}{unit} ({field})" + (f" for {of}" if of else ""),
                              f"In total, the {field}" + (f" of {of}" if of else "") + f" comes to {v}{unit}"]
        e["slots"] = [f["id"]]
        if level == "D1":
            e["instruction"] = "plain (D1): ONE sentence that names " + ", ".join(e["must_name"]) + f" and holds {v}"
        return e
    if f["kind"] == "test":
        a = fx[f["between"][0]]
        wa, wb = test_sides(f, world)
        t, m, d = ir.name(world, f["test"]), ir.name(world, a["measure"]), ir.name(world, a.get("dataset", ""))
        verdict = "significant" if f["significant"] else "not significant"
        p = f" (p = {{{f['id']}.p}})" if f.get("p") is not None else ""
        e["statement"] = f"a {t} comparing {wa} and {wb} in {m} on {d}: the difference is {verdict} at alpha " \
                         f"{f['alpha']}{p}"
        e["slots"] = sorted(ir.slots_of(f))
        e["instruction"] = f"test: ONE sentence naming the {t}, {wa} and {wb} and the verdict ({verdict}); no " \
                           "result values in this sentence"
        e["templates"] = [f"A {t} comparing {wa} and {wb} in {m} on {d} finds the difference {verdict}{p}",
                          f"The difference between {wa} and {wb} is {verdict} under the {t}{p}",
                          f"Under the {t}, {wa} and {wb} differ in a way that is {verdict}{p}"]
        return e
    raise ValueError(f"fact {f['id']} of kind {f['kind']} cannot be written")


def request(plan: dict[str, Any], sec: dict[str, Any], world: dict[str, Any], specs: dict[str, dict[str, Any]],
            sheet: dict[str, Any], pool: dict[str, dict[str, Any]], style: dict[str, list[str]],
            written: list[tuple[str, str]], stated: Counter[str],
            levels: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Everything one section call needs, as JSON-ready data."""
    levels = levels or {}
    paper = world["papers"][plan["paper"]]
    tnum = outline.table_numbers(plan)
    fx = ir.facts_by_id(world)
    facts = [fact_entry(fx[fid], world, sheet, levels.get(fid), plan["references"], stated[fid])
             for fid in sentence_facts(sec)]
    hidden = table_only(world, levels)
    shown = {c["fact"] for t in list(sec.get("tables", [])) + list(sec.get("discusses", []))
             for row in specs[t]["rows"] for c in row if "fact" in c}
    only = []
    for fid, lv in sorted(levels.items(), key=lambda x: int(re.sub(r"\D", "", x[0]) or 0)):
        if fid in fx and (fid in shown or lv.get("level") == "D4") and set(ir.slots_of(fx[fid])) & hidden:
            f = fx[fid]
            what = (f"{ir.name(world, ir.subject(f) or '')}, {ir.name(world, f['measure'])}, "
                    f"{ir.name(world, f.get('dataset', ''))}" if f["kind"] == "result" else factplan.human(
                        f.get("field", f["kind"])))
            only.append({"slots": sorted(set(ir.slots_of(f)) & hidden), "what": what,
                         "level": lv["level"]})
    view = lambda t: {"id": t, "name": f"Table {tnum[t]}", "token": f"[[{t}]]",  # noqa: E731
                      "view": tables_.render(specs[t], world, tnum[t], view="writer")}
    i, heads = 0, []
    for s in plan["sections"]:
        i += s["kind"] != "abstract"
        heads.append(assemble.heading(i, s["title"], s["kind"]))
    me = heads[[s["name"] for s in plan["sections"]].index(sec["name"])]
    refs = [{"cite": f"{{CITE:{r}}}", "ref": assemble.ref_line(r, world, pool)} for r in plan["references"]]
    mk = _math_kind(plan)
    return {
        "paper": {"title": paper["title"], "venue": paper["venue"], "year": paper["year"], "type": plan["type"],
                  "brief": plan["brief"]},
        "outline": heads,
        "section": {"id": sec["name"], "heading": me, "kind": sec["kind"], "words": sec["words"],
                    "task": sec.get("task", "")},
        "facts": facts,
        "table_only": only,
        "tables_here": [view(t) for t in sec.get("tables", [])],
        "tables_discussed": [view(t) for t in sec.get("discusses", []) if t not in sec.get("tables", [])],
        "settings": _sheet_view(sheet, world),
        "references": refs,
        "equations": plan["equations"] if sec["kind"] == mk else 0,
        "algorithm": bool(plan["algorithm"] and sec["kind"] == mk),
        "style_examples": style.get(sec["kind"], style.get("default", []))[:3],
        "written_so_far": [{"heading": h, "text": checks.ANY_MARK.sub("", t)} for h, t in written],
    }


def render_request(req: dict[str, Any]) -> str:
    """The user message of a section call: the request as labelled blocks (JSON where it is data)."""
    r = req
    out = [f"## paper\n{json.dumps(r['paper'], ensure_ascii=False)}",
           "## outline\n" + "\n".join(r["outline"]),
           f"## section\n{json.dumps(r['section'], ensure_ascii=False)}",
           "## facts\n" + ("\n".join(f"- marker {f['marker']}: {f['statement']}"
                                    + (f"\n  how: {f['instruction']}" if f.get("instruction") else "")
                                    + (f"\n  other names you may use: {', '.join(f['aliases'])}" if f.get("aliases")
                                       else "")
                                    + ("\n  (already stated in an earlier section: use new words)"
                                       if f["stated_before"] else "") for f in r["facts"])
                         or "(none: this section states no planted fact)"),
           "## table_only\n" + ("\n".join(f"- {' '.join('{' + x + '}' for x in t['slots'])} ({t['what']}; "
                                           f"{t['level']}): never write in the text" for t in r.get("table_only", []))
                                or "(none)"),
           "## tables_here\n" + ("\n\n".join(f"{t['token']} = {t['name']}\n{t['view']}" for t in r["tables_here"])
                                 or "(none)"),
           "## tables_discussed\n" + ("\n\n".join(f"{t['name']} (placed in another section)\n{t['view']}"
                                                  for t in r["tables_discussed"]) or "(none)"),
           f"## settings\n{json.dumps(r['settings'], ensure_ascii=False)}",
           "## references\n" + "\n".join(f"- {x['cite']} {x['ref']}" for x in r["references"]),
           f"## equations\n{r['equations']}", f"## algorithm\n{'yes' if r['algorithm'] else 'no'}",
           "## style_examples\n" + "\n\n".join(r["style_examples"]),
           "## written_so_far\n" + ("\n\n".join(f"### {w['heading']}\n{w['text']}" for w in r["written_so_far"])
                                    or "(none yet)")]
    if r.get("previous_answer") is not None:
        out.append("## previous_answer\n" + r["previous_answer"])
        out.append("## problems\n" + "\n".join(f"- {p}" for p in r["problems"]))
    return "\n\n".join(out) + "\n"


# ------------------------------------------------------------------ writers
class Writer(Protocol):
    model: str
    prompts: dict[str, str]
    calls: list[dict[str, Any]]

    def write(self, req: dict[str, Any]) -> str: ...

    def polish(self, req: dict[str, Any], text: str) -> str: ...


OPENERS = {
    "abstract": "We study the following problem. {brief}",
    "intro": "Ranking quality and its cost are both central to retrieval systems, and this work addresses both.",
    "related": "Our work builds on several lines of research in retrieval.",
    "method": "This section describes the approach in detail.",
    "collection": "This section describes how the collection was built.",
    "setup": "This section describes the experimental setup.",
    "results": "This section reports the main results.",
    "analysis": "This section analyses the results further.",
    "discussion": "This section discusses what the results mean.",
    "limitations": "Our study has limitations that qualify its findings.",
    "conclusion": "We summarise the findings of this work.",
    "other": "This section adds further detail.",
}


class FakeWriter:
    """Deterministic writer for tests: no model, follows every rule. A fact stated again in a later section gets
    another sentence form, so no planted wording repeats across sections."""
    model = "fake"
    prompts = {"section": "fake", "polish": "fake"}

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def _fact(self, f: dict[str, Any]) -> str:
        if f.get("templates"):
            return f"⟦{f['marker']}⟧{f['templates'][f['stated_before'] % len(f['templates'])]}.⟦/{f['marker']}⟧"
        p, v, k = f["parts"], "{" + f["marker"] + "}", f["stated_before"] % 3
        sd = " ± {" + f["marker"] + ".sd}" if p.get("sd") else ""
        if "who" in p:
            who = p["who"] + (f" without {p['without']}" if p.get("without") else "")
            st = f" ({p['setting']})" if p.get("setting") else ""
            forms = [f"{who} reaches {p['measure']} of {v}{sd} on {p['dataset']}{st}",
                     f"Measured on {p['dataset']}{st}, the {p['measure']} score of {who} comes to {v}{sd}",
                     f"In {p['measure']}, {who} obtains {v}{sd} when evaluated on {p['dataset']}{st}"]
        else:
            what = ir.FIELD_WORDS.get(p["field"], p["field"])
            forms = [f"{p['dataset']} has {v} {what}", f"For {p['dataset']}, the count of {what} is {v}",
                     f"The {what} of {p['dataset']} amount to {v}"]
        return f"⟦{f['marker']}⟧{forms[k]}.⟦/{f['marker']}⟧"

    def write(self, req: dict[str, Any]) -> str:
        self.calls.append({"step": "write", "section": req["section"]["id"], "model": "fake"})
        kind = req["section"]["kind"]
        brief = req["paper"]["brief"]
        out = [OPENERS.get(kind, OPENERS["other"]).format(brief=brief)]
        if kind in ("intro", "related"):
            for i, r in enumerate(req["references"]):
                out.append(["Earlier work studied related questions {c}.", "A second line of work is {c}.",
                            "Further related work appears in {c}."][i % 3].format(c=r["cite"]))
        s = req["settings"]
        if kind == "setup":
            if s.get("significance_test"):
                out.append(f"We test significance with a {s['significance_test']} at level {s['alpha']}"
                           + (f" with {s['correction']} correction." if s.get("correction") else "."))
            if s.get("runs"):
                out.append(f"Every configuration is run {s['runs']} times.")
        out += [self._fact(f) for f in req["facts"]]
        paras = [" ".join(out)]
        for t in req["tables_here"]:
            paras.append(f"{t['name']} gives the details.\n\n{t['token']}")
        for t in req["tables_discussed"]:
            paras.append(f"As {t['name']} shows, the pattern holds across the settings we report.")
        if req["equations"]:
            for k in range(1, req["equations"] + 1):
                paras.append(f"Equation ({k}) defines the next quantity.\n\n$$\nx_{{{k}}} = f_\\theta(q, d_i) "
                             f"\\tag{{{k}}}\n$$")
        if req["algorithm"]:
            paras.append("Algorithm 1 gives the procedure.\n\n```text\nAlgorithm 1: inference\nInput: query q, "
                         "candidates d_1 ... d_K\nfor t = 1 to K do\n    score d_t\nend for\n```")
        return "\n\n".join(paras)

    def polish(self, req: dict[str, Any], text: str) -> str:
        self.calls.append({"step": "polish", "section": req["section"]["id"], "model": "fake"})
        return text


def clean_reply(text: str, heading: str) -> str:
    t = text.strip()
    m = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*)\n```", t, re.S)
    if m:
        t = m.group(1).strip()
    lines = t.split("\n")
    if lines and (lines[0].startswith("#") or lines[0].strip().lower() in (
            heading.lower(), re.sub(r"^\d+\s+", "", heading).lower())):
        t = "\n".join(lines[1:]).strip()
    return t


class HaikuWriter:
    """claude-haiku-5-5 through the Claude gateway (modelcall.claude_model); every reply cached in `cache_path`."""

    def __init__(self, cache_path: Path, timeout_s: float = 900, max_tokens: int = 8000) -> None:
        os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
        from modelcall import JsonlCache, PlainTextReply, claude_model, load_prompt
        from modelcall.gateway import CallSettings
        self.section_prompt = load_prompt(PROMPTS / SECTION_PROMPT, PlainTextReply)
        self.polish_prompt = load_prompt(PROMPTS / POLISH_PROMPT, PlainTextReply)
        self.cache = JsonlCache(cache_path)
        self.m = claude_model()
        self.model = "claude-haiku-5-5"
        self.settings = CallSettings(temperature=0.0, seed=0, max_tokens=max_tokens)
        self.timeout_s = timeout_s
        self.prompts = {"section": SECTION_PROMPT, "polish": POLISH_PROMPT}
        self.calls: list[dict[str, Any]] = []

    def _ask(self, prompt: Any, user: str, step: str, section: str) -> str:
        from modelcall import ModelCallError, ask_sync, default_key
        key = default_key(prompt, user, self.m, self.settings)
        for attempt in (1, 2):
            t0 = time.time()
            try:
                a = ask_sync(prompt, user, model=self.m, settings=self.settings, cache=self.cache, key=key,
                             timeout_s=self.timeout_s)
            except ModelCallError as e:
                self.calls.append({"step": step, "section": section, "ok": False, "reason": e.reason[:200]})
                if attempt == 2:
                    raise
                continue
            self.calls.append({"step": step, "section": section, "ok": True, "model": a.model,
                               "served_model": a.served_model, "prompt": prompt.name, "prompt_sha256": prompt.sha256,
                               "input_tokens": a.input_tokens, "output_tokens": a.output_tokens, "cached": a.cached,
                               "seconds": round(time.time() - t0, 1)})
            return a.output.text
        raise AssertionError("unreachable")

    def write(self, req: dict[str, Any]) -> str:
        step = "repair" if req.get("previous_answer") is not None else "write"
        return clean_reply(self._ask(self.section_prompt, render_request(req), step, req["section"]["id"]),
                           req["section"]["heading"])

    def polish(self, req: dict[str, Any], text: str) -> str:
        user = (f"## section\n{req['section']['heading']} ({req['section']['kind']}, about {req['section']['words']} "
                f"words)\n\n## settings\n{json.dumps(req['settings'], ensure_ascii=False)}\n\n## text\n{text}\n")
        return clean_reply(self._ask(self.polish_prompt, user, "polish", req["section"]["id"]),
                           req["section"]["heading"])


# ------------------------------------------------------------------ one paper
def tokens(text: str) -> Counter[str]:
    return Counter(m.group() for m in TOKENS.finditer(text))


def _errors(ps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [p for p in ps if p["level"] == "error"]


def write_paper(plan: dict[str, Any], world: dict[str, Any], specs: dict[str, dict[str, Any]],
                sheet: dict[str, Any], pool: dict[str, dict[str, Any]], style: dict[str, list[str]],
                writer: Writer, forbidden: list[float] | tuple[float, ...] = (), vocab: dict[str, list[str]] | None
                = None, max_repairs: int = 2, polish: bool = True, levels: dict[str, dict[str, Any]] | None = None
                ) -> tuple[dict[str, Any], dict[str, Any]]:
    """Write, check, polish, fill one paper. Returns (paper.json object, marked bodies + log). levels: the
    paper's question facts {fact: {level D1-D4, aliases, relative_to}} (factplan); their difficulty is checked on
    the finished paper."""
    pid = plan["paper"]
    levels = levels or {}
    extra = factplan.extra_slots(world, levels)
    allowed_typed = tables_.sheet_values(sheet)        # alpha 0.05 is a convention, not a published result
    forbidden = [v for v in forbidden if canon(str(v)) not in allowed_typed]
    c0 = len(getattr(writer, "calls", []))
    bodies: dict[str, str] = {}
    log: list[dict[str, Any]] = []
    written: list[tuple[str, str]] = []
    stated: Counter[str] = Counter()
    reqs: dict[str, dict[str, Any]] = {}
    ctxs: dict[str, checks.Ctx] = {}
    repairs: list[str] = []

    def attempt(req: dict[str, Any], ctx: checks.Ctx, words: int, text: str | None,
                extra: list[dict[str, Any]] | None = None) -> tuple[str, list[dict[str, Any]], int]:
        """Write (or repair `text` for `extra` problems) until the section checks pass or repairs run out."""
        n = 0
        if text is None:
            text = writer.write(req)
            n = 1
            probs = checks.section(text, ctx, words)
        else:
            probs = checks.section(text, ctx, words) + (extra or [])
        r = 0
        while _errors(probs) and r < max_repairs:
            r += 1
            fix = dict(req, previous_answer=text, problems=[f"[{p['check']}] {p['message']} (fix: {p['fix']})"
                                                            for p in _errors(probs)])
            text = writer.write(fix)
            n += 1
            probs = checks.section(text, ctx, words)
        return text, probs, n

    for sec in plan["sections"]:
        ctx = section_ctx(plan, sec, world, specs, sheet, vocab, levels)
        req = request(plan, sec, world, specs, sheet, pool, style, written, stated, levels)
        reqs[sec["name"]], ctxs[sec["name"]] = req, ctx
        text, probs, n = attempt(req, ctx, sec["words"], None)
        entry = {"section": sec["name"], "calls": n, "problems": probs, "polish": "skipped"}
        if polish and not _errors(probs):
            p = writer.polish(req, text)
            if tokens(p) != tokens(text):
                entry["polish"] = "undone: tokens changed"
            elif _errors(pp := checks.section(p, ctx, sec["words"])):
                entry["polish"] = "undone: " + "; ".join(sorted({x["check"] for x in _errors(pp)}))
            else:
                text, probs, entry["polish"] = p, pp, "kept"
        bodies[sec["name"]] = text
        log.append(entry)
        if n > 1:
            repairs.append(sec["name"])
        written.append((req["section"]["heading"], text))
        for f in ctx.facts:
            stated[f] += 1

    def paper_problems() -> list[dict[str, Any]]:
        spans: dict[str, list[tuple[str, str]]] = {}
        for sid, body in bodies.items():
            for m in re.finditer(r"⟦([A-Z][A-Za-z0-9-]*)⟧(.*?)⟦/\1⟧", body, re.S):
                spans.setdefault(m.group(1), []).append((sid, m.group(2)))
        return checks.repeats([(s["name"], bodies[s["name"]]) for s in plan["sections"]], spans)

    for p in paper_problems():                       # one repair per section that repeats a fact's wording
        sid = p["paragraph"]
        sec = next(s for s in plan["sections"] if s["name"] == sid)
        req = dict(reqs[sid], written_so_far=[w for w in reqs[sid]["written_so_far"]])
        text, probs, n = attempt(req, ctxs[sid], sec["words"], bodies[sid], [p])
        if not _errors(probs):
            bodies[sid] = text
            repairs.append(sid)
        log.append({"section": sid, "calls": n, "problems": probs, "polish": "skipped", "paper_check": p["message"]})

    section_probs = [p for e in log for p in e["problems"]]
    last = {}
    for e in log:
        last[e["section"]] = e["problems"]
    problems = [p for ps in last.values() for p in ps] + paper_problems()
    filled = assemble.fill(plan, world, specs, bodies, pool, extra)
    where = pid
    n_secs = sum(s["kind"] != "abstract" for s in plan["sections"])
    problems += checks.xrefs(filled["text"], n_secs, len(plan["tables"]), plan["equations"], where)
    problems += checks.final(filled["text"], where)
    problems += checks.real_values(filled["text"], forbidden, where)
    problems += assemble.positions(filled, bodies, world, where, extra)
    placed = checks.placements(plan, filled["spans"], where)
    problems += [checks.problem("placement", where, f"{p['fact']} is not found at its planned place "
                                f"({p['form']} in {p['table'] or p['section']})", "fix the paper builder")
                 for p in placed if not p["found"]]
    levels_found = checks.difficulty(filled["text"], difficulty_specs(world, levels, extra), where)
    problems += checks.difficulty_problems(levels_found, where)
    status = "failed" if _errors(problems) else "ok"
    paper = world["papers"][pid]
    calls = getattr(writer, "calls", [])
    out = {"format": "paperfactory.paper/1", "paper": pid, "title": paper["title"], "authors": paper["authors"],
           "year": paper["year"], "venue": paper["venue"], "plan_sha256": plan_sha256(plan),
           "writer": {"model": writer.model, "prompt": writer.prompts["section"], "polish": writer.prompts["polish"]},
           "status": status, "problems": problems, "repairs": sorted(set(repairs)), "type": plan["type"],
           "text": filled["text"], "paragraphs": filled["paragraphs"], "spans": filled["spans"],
           "numbers": filled["numbers"], "references": filled["references"], "tables": filled["tables"],
           "checks": {c: [p for p in problems if p["check"] == c] for c in sorted({p["check"] for p in problems})},
           "calls": calls[c0:]}
    for e in log:
        for sp in out["paragraphs"]:
            if sp["id"] == e["section"]:
                sp["attempt"] = max(sp["attempt"], e["calls"])
    draft = out["text"]
    if status == "failed":       # paper.schema.json: a failed paper has no text and no positions
        out.update(text="", paragraphs=[], spans=[], numbers=[])
    errs = formats.validate(out, "paper")
    if errs:
        out["problems"].append(checks.problem("schema", pid, "; ".join(errs[:5]), "fix the paper builder"))
        out["status"] = "failed"
    return out, {"draft_text": draft, "bodies": bodies, "log": log, "section_problems": section_probs, "requests": reqs,
                 "placements": placed, "difficulty": levels_found}


def difficulty_specs(world: dict[str, Any], levels: dict[str, dict[str, Any]], extra: dict[str, str]
                     ) -> list[dict[str, Any]]:
    """checks.difficulty specs of a paper's question facts (printed value, name groups, what a D3 row must not
    hold, a D4 fact's printed difference and other value)."""
    fx = ir.facts_by_id(world)
    slot = {**ir.slots(world), **extra}
    out = []
    for fid, lv in levels.items():
        f = fx.get(fid)
        if f is None or lv.get("level") not in checks.LEVELS:
            continue
        key = fid + ".p" if f["kind"] == "test" else fid
        if key not in slot and f["kind"] != "test":
            continue
        sp = {"fact": fid, "level": lv["level"], "value": slot.get(key), "need": name_groups(f, world, lv),
              "avoid": (_names(world, f.get("dataset", "")) if f["kind"] == "result" else [])
              + factplan.setting_strings(f.get("setting"))}
        if lv["level"] == "D4" and lv.get("relative_to"):
            sp.update(diff=slot.get(fid + ".diff"), other=slot.get(lv["relative_to"]))
        out.append(sp)
    return out


