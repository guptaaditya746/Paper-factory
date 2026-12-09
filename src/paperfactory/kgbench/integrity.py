"""Material integrity of each written paper (CONTRACT section 5): one Haiku check per paper, one local repair.

Python does everything that is not about meaning: `papers.check_paper` (ids, tables, numbers, DOIs, length, citations
and chronology through `papers.check_citations`), passage ids, block locating, splicing, and the decision what is
resolved. Haiku only judges meaning (prompts/check_paper_integrity.md) and rewrites the flagged paragraphs
(papers.repair_blocks). Per paper: check -> repair the flagged paragraphs once -> check the changed paragraphs once.
Every issue found and its outcome is recorded in private/integrity.json. An issue the single repair did not resolve
(and any issue the recheck finds in a sentence the repair wrote or changed) stops the run with a StageError; the
reviewer is noisy, so nothing is dropped silently, but nothing is repaired a second time either. A recheck issue that
names only sentences the repair left untouched is recorded as `recheck_unchanged` and does not stop the run: the one
complete check already read those sentences, and the recheck exists to verify the repair.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import Config, StageError, ask_items

KINDS = ("contradiction", "invented_finding", "unsupported_conclusion", "missing_contribution", "invalid_scope",
         "wrong_attribution", "numeric_inconsistency")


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


def _check(pid: str, doc: str, view: dict, cfg: Config, focus: set[str] | None, tag: str) -> tuple[list[dict], int]:
    """One check_paper_integrity call -> (issues, number of unusable issue items). focus = block ids under review."""
    ps = P.passages(doc)
    shown = {x["id"] for x in ps if focus is None or x["block"] in focus}
    promised = {x["id"] for x in view["promised"]}

    def item(it) -> list[str]:
        if not isinstance(it, dict) or it.get("kind") not in KINDS:
            return [f"kind must be one of {list(KINDS)}"]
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

    good, bad = ask_items(cfg, f"integrity.check.{pid}{tag}", "check_paper_integrity", "issues", item, effort="low",
                          world=view, scope="whole paper" if focus is None else "only the passages with ids",
                          paper=P.numbered(doc, focus))
    block = {x["id"]: x["block"] for x in ps}
    return [{"kind": g["kind"], "passages": g["passages"], "promised": g.get("promised") if g["kind"] == "missing_contribution"
             else None, "detail": g["detail"].strip(), "blocks": sorted({block[i] for i in g["passages"]})}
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


def check_paper_integrity(pid: str, doc: str, brief: dict, study: dict, view: dict, cfg: Config) -> tuple[str, dict]:
    """(final text, record). The record lists every issue with `resolved` and the issues that remain."""
    rec: dict = {"issues": [], "repair": None, "recheck_issues": [], "recheck_unchanged": [], "unusable_items": 0,
                 "python": [], "remaining": []}
    found, rec["unusable_items"] = _check(pid, doc, view, cfg, None, "")
    rec["issues"] = [{"id": f"{pid}.i{n}", **i} for n, i in enumerate(found, 1)]
    new = doc
    if found:
        targets = _targets(doc, rec["issues"], view)
        if targets:
            new, changed, remap, rejected = P.repair_blocks(pid, doc, brief, targets, _knowledge(view, brief), cfg, study)
            rec["repair"] = {"targets": sorted(targets), "changed_blocks": sorted(changed), "rejected_edits": rejected}
            if changed:
                again, n = _check(pid, new, view, cfg, changed, ".recheck")
                rec["unusable_items"] += n
                # The recheck verifies the repair. An issue that names only sentences the repair left exactly as they
                # were is a second look at text the complete check already passed: recorded, not a result of the repair.
                before = {" ".join(x["text"].split()) for x in P.passages(doc)}
                text = {x["id"]: " ".join(x["text"].split()) for x in P.passages(new)}
                for i in again:
                    old_text = bool(i["passages"]) and all(text[k] in before for k in i["passages"])
                    rec["recheck_unchanged" if old_text else "recheck_issues"].append(i)
            else:
                new = doc
        was = {b["id"]: b for b in P.blocks(doc)}
        left = {_key(i) for i in rec["recheck_issues"]}
        for i in rec["issues"]:
            moved = any(remap((was[b]["start"], was[b]["end"])) is None for b in i["target_blocks"]) \
                if rec["repair"] and rec["repair"]["changed_blocks"] else False
            i["resolved"] = moved and _key(i) not in left
    rec["python"] = P.check_paper(new, brief, study)
    rec["remaining"] = ([i["id"] for i in rec["issues"] if not i["resolved"]] if found else []) \
        + [f"{pid}.recheck{n}" for n, i in enumerate(rec["recheck_issues"], 1) if _key(i) not in {_key(x) for x in rec["issues"]}] \
        + [f"{pid}.python: {f}" for f in rec["python"]]
    return new, rec


def check_integrity(papers: dict[str, str], study: dict, briefs: dict, cfg: Config) -> dict:
    """Check, repair once and recheck every paper, oldest cited paper first. Returns {"papers", "report"}; writes
    private/integrity.json; raises StageError (details: the report) when any paper keeps a material defect."""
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
    remaining = {pid: r["remaining"] for pid, r in report.items() if r["remaining"]}
    if remaining:
        raise StageError("integrity", "material defects remain after the one repair: " + json.dumps(remaining)[:600],
                         {"remaining": remaining, "report": report, "papers": finals})
    return {"papers": {pid: finals[pid] for pid in papers}, "report": report}


def counts(report: dict) -> dict:
    iss = [i for r in report.values() for i in r["issues"]]
    return {"issues_found": len(iss), "issues_resolved": sum(bool(i.get("resolved")) for i in iss),
            "issues_by_kind": {k: sum(i["kind"] == k for i in iss) for k in KINDS if any(i["kind"] == k for i in iss)},
            "papers_repaired": sum(bool(r["repair"] and r["repair"]["changed_blocks"]) for r in report.values()),
            "recheck_issues": sum(len(r["recheck_issues"]) for r in report.values()),
            "recheck_on_unchanged_text": sum(len(r.get("recheck_unchanged") or []) for r in report.values())}
