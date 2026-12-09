"""Material integrity of each written paper (CONTRACT section 5): one Haiku check per paper, bounded local repairs.

Python does everything that is not about meaning: `papers.check_paper` (ids, tables, numbers, DOIs, length, citations
and chronology through `papers.check_citations`), passage ids, locating, splicing, the origin of an issue and the
decision what is resolved. Haiku judges meaning and severity (prompts/check_paper_integrity.md) and rewrites flagged
text (prompts/repair_passages.md).

Severity-based acceptance. Every issue carries `severity` (Haiku: "material" changes scientific meaning, methodological
validity or benchmark correctness; "minor" does not) and `origin` (Python: "introduced_by_repair" when it names a
sentence a repair wrote or changed, else "pre_existing"). Minor issues are recorded and never block. Per paper:
  1. one check of the whole paper;
  2. material issues: one repair of the flagged paragraphs, one recheck of the changed paragraphs;
  3. material issues that are still open (reported by the recheck, of either origin, or not touched by the paragraph
     repair): one sentence-level correction of exactly those sentences, one recheck of exactly those sentences.
Nothing is repaired a third time and no paper is rewritten. Successful repairs are always kept. A material issue left
after step 3 does not stop the run: it is listed in `remaining`, and the collection is finished as a development
artifact (generate: status "development_only"; the audit check `paper_integrity` fails). Everything is recorded in
private/integrity.json.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import Config, ask_items

KINDS = ("contradiction", "invented_finding", "unsupported_conclusion", "missing_contribution", "invalid_scope",
         "wrong_attribution", "numeric_inconsistency")
SEVERITIES = ("material", "minor")


def _best_block(doc: str, text: str) -> dict | None:
    """The text block with the highest word overlap with `text` (where a missing contribution belongs)."""
    want = P._toks(text)
    cands = [b for b in P.blocks(doc) if b["kind"] == "text"]
    if not want or not cands:
        return cands[0] if cands else None
    return max(cands, key=lambda b: (len(want & P._toks(doc[b["start"]:b["end"]])), -b["start"]))


def world_view(study: dict, pid: str, docs: dict[str, str]) -> dict:
    """What one paper is checked against: its statements, designs, the entities they use (the named methods, data,
    groups and measures with their descriptions, as the writer saw them), tables (captions; the cells are in the paper and
    come from the world), single measured values, promised contributions (ids C1..) and what it says about cited
    papers with the cited paper's own wording."""
    paper = next(p for p in study["papers"] if p["id"] == pid)
    by = {p["id"]: p for p in study["propositions"]}
    own = [p for p in study["propositions"] if p["paper"] == pid]
    claims = []
    for c in own:
        if c["type"] == "AttributedClaim" and c.get("about") in by:
            cited = c["attributes_to"]
            claims.append({"cited_paper": next(p["title"] for p in study["papers"] if p["id"] == cited),
                           "attributed": c["statement"], "fidelity": c["fidelity"],
                           "cited_passages": P.published_passages(docs[cited], [by[c["about"]]["statement"]])
                           if cited in docs else []})
    return {"statements": [{k: p[k] for k in ("id", "type", "status", "statement", "scope")}
                           for p in own if p["type"] != "AttributedClaim"],
            "designs": [{k: d[k] for k in ("id", "kind", "description")} for d in study["designs"] if d["paper"] == pid],
            "entities": P.paper_entities(study, pid),
            "tables": [{"table": f"Table {t['id'][1:]}", "kind": t["kind"], "caption": t["caption"]}
                       for t in P.render_tables(study, pid)],
            "values": P.single_values(study, pid),
            "promised": [{"id": x["id"].split(".")[1], "what": x["what"], "delivered_by": x["delivered_by"]}
                         for x in paper.get("promised") or []],
            "cited_claims": claims}


def _knowledge(view: dict, brief: dict) -> list[dict]:
    """The controlled commitments handed to the paragraph repair."""
    out = [{"statement": s["statement"], "status": s["status"], "scope": s["scope"]} for s in view["statements"]]
    out += [{"promised_contribution": x["what"], "delivered_by": x["delivered_by"]} for x in view["promised"]]
    out += [{"described": f"{d['kind']}: {d['description']}"} for d in view.get("designs", [])]
    out += [{"described": f"{e['name']} ({e['kind']}): {e['description']}"} for e in view.get("entities", []) if e.get("description")]
    for ct in brief.get("cites", []):
        out += [{"statement": c["attributed"], "about_cited_paper": ct["title"], "instruction": c["instruction"]}
                for c in ct["claims"]]
    return out


def _check(pid: str, doc: str, view: dict, cfg: Config, focus: set[str] | None, tag: str,
           only: set[str] | None = None) -> tuple[list[dict], int]:
    """One check_paper_integrity call -> (issues, number of unusable issue items). focus = block ids under review;
    only = passage ids under review (sentence-level recheck)."""
    ps = P.passages(doc)
    shown = {x["id"] for x in ps if (focus is None or x["block"] in focus) and (only is None or x["id"] in only)}
    promised = {x["id"] for x in view["promised"]}

    def item(it) -> list[str]:
        if not isinstance(it, dict) or it.get("kind") not in KINDS:
            return [f"kind must be one of {list(KINDS)}"]
        if it.get("severity") not in SEVERITIES:
            return [f"severity must be one of {list(SEVERITIES)}"]
        if not isinstance(it.get("detail"), str) or not it["detail"].strip():
            return ["detail must be non-empty text"]
        ids = it.get("passages")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            return ["passages must be a list of passage ids"]
        if bad := [i for i in ids if i not in shown]:
            return [f"passages {bad} are not shown with ids"]
        if it["kind"] == "missing_contribution":
            return [] if it.get("promised") in promised else [f"promised must be one of {sorted(promised)}"]
        return [] if ids else ["passages must name at least one passage"]

    whole = focus is None and only is None
    good, bad = ask_items(cfg, f"integrity.check.{pid}{tag}", "check_paper_integrity", "issues", item, effort="low",
                          world=view, scope="whole paper" if whole else "only the passages with ids",
                          paper=P.numbered(doc, focus, only=only))
    block = {x["id"]: x["block"] for x in ps}
    return [{"kind": g["kind"], "severity": "material" if g["kind"] == "missing_contribution" else g["severity"],
             "passages": g["passages"], "promised": g.get("promised") if g["kind"] == "missing_contribution" else None,
             "detail": g["detail"].strip(), "blocks": sorted({block[i] for i in g["passages"]})}
            for g in good], len(bad)


def _targets(doc: str, issues: list[dict], view: dict) -> dict[str, list[str]]:
    """block id -> problem texts, text blocks only. A missing contribution without passages goes where it fits best."""
    bls = {b["id"]: b for b in P.blocks(doc)}
    what = {x["id"]: x["what"] for x in view["promised"]}
    out: dict[str, list[str]] = {}
    for i in issues:
        ids = i["blocks"] or ([b["id"]] if i["kind"] == "missing_contribution" and (b := _best_block(doc, what[i["promised"]])) else [])
        i["target_blocks"] = [b for b in ids if bls[b]["kind"] == "text"]
        for b in i["target_blocks"]:
            out.setdefault(b, []).append(f"{i['kind']}: {i['detail']}")
    return out


def _key(i: dict) -> tuple:
    return (i["kind"], i.get("promised"))


def _norm(text: str) -> str:
    return " ".join(text.split())


def _material(issues: list[dict]) -> list[dict]:
    return [i for i in issues if i.get("severity") == "material"]


def _repair_paragraphs(pid: str, doc: str, brief: dict, study: dict | None, view: dict, material: list[dict],
                       rec: dict, cfg: Config) -> tuple[str, list[tuple[dict, list[str]]]]:
    """Step 2: one repair of the flagged paragraphs and one recheck of the changed ones. Returns the text and the
    material issues still open, each with the ids of its sentences in that text (for the sentence-level correction)."""
    targets = _targets(doc, material, view)
    new, changed, remap = doc, set(), (lambda span: span)
    if targets:
        new, changed, remap, rejected = P.repair_blocks(pid, doc, brief, targets, _knowledge(view, brief), cfg, study)
        rec["repair"] = {"targets": sorted(targets), "changed_blocks": sorted(changed), "rejected_edits": rejected}
    if changed:
        again, n = _check(pid, new, view, cfg, changed, ".recheck")
        rec["unusable_items"] += n
        before = {_norm(x["text"]) for x in P.passages(doc)}
        text = {x["id"]: _norm(x["text"]) for x in P.passages(new)}
        for n, i in enumerate(again, 1):           # origin: did the repair write or change a sentence the issue names?
            ours = not i["passages"] or any(text[k] not in before for k in i["passages"])
            rec["recheck_issues"].append({"id": f"{pid}.r{n}", "origin": "introduced_by_repair" if ours else "pre_existing", **i})
    else:
        new = doc
    was = {b["id"]: b for b in P.blocks(doc)}
    old = {x["id"]: x for x in P.passages(doc)}
    at = {x["start"]: x["id"] for x in P.passages(new)}
    pending = [(i, list(i["passages"])) for i in _material(rec["recheck_issues"])]
    for i in material:
        i["repaired"] = bool(changed) and any(remap((was[b]["start"], was[b]["end"])) is None for b in i["target_blocks"])
        if not i["repaired"]:                      # the paragraph repair left it as it was: same sentences, new ids
            spans = [remap((old[k]["start"], old[k]["end"])) for k in i["passages"]]
            pending.append((i, [at[a] for a, _ in filter(None, spans) if a in at]))
    return new, pending


def _correct_sentences(pid: str, doc: str, brief: dict, study: dict | None, view: dict,
                       pending: list[tuple[dict, list[str]]], rec: dict, cfg: Config,
                       tag: str = "") -> tuple[str, dict[str, tuple[int, int]]]:
    """Step 3: one sentence-level correction of the sentences the open material issues name, and one recheck of
    exactly the corrected sentences. Sets `resolved` on every pending issue. Returns the text and
    {old passage id: span of its corrected text} (empty span = the sentence was removed)."""
    ps = {x["id"]: x for x in P.passages(doc)}
    targets: dict[str, list[str]] = {}
    for i, ids in pending:
        i["sentences"] = [k for k in ids if k in ps and ps[k]["kind"] == "sentence"]
        for k in i["sentences"]:
            targets.setdefault(k, []).append(f"{i['kind']}: {i['detail']}")
    rec["correction"] = {"targets": sorted(targets), "changed": [], "rejected_edits": [], "recheck_issues": []}
    fixed, spans = doc, {}
    if targets:
        fixed, spans, rejected = P.repair_sentences(pid, doc, brief, targets, _knowledge(view, brief), cfg, study, tag)
        rec["correction"] |= {"changed": sorted(spans), "rejected_edits": rejected,
                              "sentences": {k: {"before": ps[k]["text"], "after": fixed[a:b]} for k, (a, b) in spans.items()}}
    after = P.passages(fixed)
    now = {k: [x["id"] for x in after if x["start"] < b and a < x["end"]] for k, (a, b) in spans.items()}
    only = {n for ids in now.values() for n in ids}
    if only:
        again, n = _check(pid, fixed, view, cfg, None, f".recheck2{tag}", only=only)
        rec["unusable_items"] += n
        rec["correction"]["recheck_issues"] = [{"id": f"{pid}.c{n}", "origin": "introduced_by_repair", **i}
                                               for n, i in enumerate(again, 1)]
    for i, _ in pending:                           # corrected (one named sentence is enough) and clean on the recheck
        done = {n for k in i["sentences"] if k in spans for n in now[k]}
        later = [c["id"] for c in _material(rec["correction"]["recheck_issues"]) if done & set(c["passages"])]
        i["resolved"] = any(k in spans for k in i["sentences"]) and not later
        if later:                                  # the defect lives on in the corrected sentence: that issue is listed
            i["superseded_by"] = later
    return fixed, spans


def _finish(pid: str, doc: str, brief: dict, study: dict | None, rec: dict) -> None:
    """`minor` (accepted, recorded) and `remaining` (material and open, or a Python check failure) of one record."""
    every = rec["issues"] + rec["recheck_issues"] + ((rec.get("correction") or {}).get("recheck_issues") or [])
    rec["minor"] = [i["id"] for i in every if i.get("severity") == "minor"]
    rec["python"] = P.check_paper(doc, brief, study)
    rec["remaining"] = [i["id"] for i in _material(every) if not i.get("resolved") and not i.get("superseded_by")] \
        + [f"{pid}.python: {f}" for f in rec["python"]]


def check_paper_integrity(pid: str, doc: str, brief: dict, study: dict, view: dict, cfg: Config) -> tuple[str, dict]:
    """(final text, record). The record lists every issue with severity, origin and `resolved`, the minor issues that
    were accepted and the material issues that remain (see the module docstring for the three bounded steps)."""
    rec: dict = {"issues": [], "repair": None, "recheck_issues": [], "correction": None, "unusable_items": 0,
                 "python": [], "minor": [], "remaining": []}
    found, rec["unusable_items"] = _check(pid, doc, view, cfg, None, "")
    rec["issues"] = [{"id": f"{pid}.i{n}", "origin": "pre_existing", **i} for n, i in enumerate(found, 1)]
    material, new = _material(rec["issues"]), doc
    if material:
        new, pending = _repair_paragraphs(pid, doc, brief, study, view, material, rec, cfg)
        if pending:
            new, _ = _correct_sentences(pid, new, brief, study, view, pending, rec, cfg)
        for i in _material(rec["recheck_issues"]):
            i.setdefault("resolved", False)
        for i in material:                         # repaired paragraph: resolved unless the same kind is still open;
            if i["repaired"]:                      # then the later issue is the one that is listed
                later = [r["id"] for r in _material(rec["recheck_issues"]) if not r["resolved"] and _key(r) == _key(i)]
                i["resolved"] = not later
                if later:
                    i["superseded_by"] = later
            i.setdefault("resolved", False)
    _finish(pid, new, brief, study, rec)
    return new, rec


def correct_recorded(pid: str, docs: dict[str, str], study: dict, brief: dict, rec: dict, passages: list[str],
                     cfg: Config) -> tuple[str, dict, dict[tuple[int, int], tuple[int, int]]]:
    """A sentence-level correction of an existing paper, for issues that an earlier run recorded and released
    (for example `recheck_unchanged` of the rule before severities). `passages` names the sentences; every recorded
    issue that names one of them is corrected as material. Nothing else in the paper changes. Returns (text, updated
    record, {old sentence span: span of its corrected text})."""
    doc, rec = docs[pid], json.loads(json.dumps(rec))
    old = {x["id"]: x for x in P.passages(doc)}
    every = rec["issues"] + rec["recheck_issues"] + (rec.get("recheck_unchanged") or [])
    picked = [i for i in every if set(i["passages"]) & set(passages)]
    for n, i in enumerate(picked, 1):
        i.setdefault("id", f"{pid}.u{n}")
        i |= {"severity": "material", "origin": i.get("origin", "pre_existing")}
    rec["recheck_issues"] += [i for i in rec.pop("recheck_unchanged", []) if i not in rec["recheck_issues"]]
    new, spans = _correct_sentences(pid, doc, brief, study, world_view(study, pid, docs),
                                    [(i, [k for k in i["passages"] if k in passages]) for i in picked], rec, cfg, ".recorded")
    _finish(pid, new, brief, study, rec)
    return new, rec, {(old[k]["start"], old[k]["end"]): span for k, span in spans.items()}


def check_integrity(papers: dict[str, str], study: dict, briefs: dict, cfg: Config) -> dict:
    """Check every paper and repair it within the bounded steps, oldest cited paper first. Returns {"papers",
    "report"} and writes private/integrity.json. Never raises for a defect: material issues that stay open are in
    `report[pid]["remaining"]` (see `unresolved`), and the caller finishes the collection as a development artifact."""
    deps = {p["id"]: [c for c in p.get("cites", []) if c in papers] for p in study["papers"] if p["id"] in papers}
    finals: dict[str, str] = {}
    report: dict[str, dict] = {}
    todo = list(papers)
    while todo:
        ready = [p for p in todo if all(c in finals for c in deps.get(p, []))] or todo[:1]

        def one(pid):
            view = world_view(study, pid, finals)
            return check_paper_integrity(pid, papers[pid], briefs[pid], study, view, cfg)
        with ThreadPoolExecutor(max(1, cfg.workers)) as ex:
            for pid, (doc, rec) in zip(ready, ex.map(one, ready)):
                finals[pid], report[pid] = doc, rec
        todo = [p for p in todo if p not in finals]
    (cfg.out / "private" / "integrity.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    if left := unresolved(report):
        cfg.event("integrity", "material_defects_remain", remaining=left)
    return {"papers": {pid: finals[pid] for pid in papers}, "report": report}


def unresolved(report: dict | None) -> dict[str, list[str]]:
    """{paper id: ids of the material issues the bounded repairs left open}. Not empty = the collection is a
    development artifact, not a verified benchmark."""
    return {pid: list(r["remaining"]) for pid, r in (report or {}).items() if r.get("remaining")}


def counts(report: dict) -> dict:
    first = [i for r in report.values() for i in r["issues"]]
    later = [i for r in report.values() for i in r["recheck_issues"] + ((r.get("correction") or {}).get("recheck_issues") or [])]
    return {"issues_found": len(first), "issues_resolved": sum(bool(i.get("resolved")) for i in first),
            "issues_by_kind": {k: sum(i["kind"] == k for i in first) for k in KINDS if any(i["kind"] == k for i in first)},
            "papers_repaired": sum(bool(r["repair"] and r["repair"]["changed_blocks"]) for r in report.values()),
            "recheck_issues": len(later),
            "recheck_on_unchanged_text": sum(i.get("origin") == "pre_existing" for i in later)
            + sum(len(r.get("recheck_unchanged") or []) for r in report.values()),
            "sentences_corrected": sum(len((r.get("correction") or {}).get("changed") or []) for r in report.values()),
            "minor_accepted": sum(len(r.get("minor") or []) for r in report.values()),
            "material_unresolved": sum(len(r["remaining"]) for r in report.values())}
