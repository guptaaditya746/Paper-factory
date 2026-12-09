"""Generate one synthetic collection (CONTRACT section 8), five stages:
world -> papers -> integrity -> questions and gold -> validation (+ audit gate in _write_outputs).

    uv run python -m paperfactory.kgbench.generate --idea "..." --options '{"citation_errors": 1}' \
        --out ../../runs/kgbench/collection_001

Every stage runs through `llm.cached` with all upstream values as inputs and only its own prompts in the key. On any
exception a manifest with status "failed" (failed stage, error, events, calls, usage, artifacts so far) is written
and the error re-raised. Resume = run again into the same folder: finished stages are replayed from the stage cache.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from paperfactory.kgbench import audit as audit_, benchmark, integrity, papers as papers_, study as study_, validation
from paperfactory.kgbench.llm import (Config, StageError, cached, previous, prompt_versions, sha, usage_by_question,
                                       usage_by_stage, usage_totals)

SETTINGS = ("workers", "retries", "n_papers", "n_questions", "n_candidates",
            "min_kept", "retries_by_stage", "budgets", "total_budget")
STAGE_PROMPTS = {
    "world": ["generate_world", "review_world", "repair_world"],
    "briefs": [],
    "papers": ["write_paper"],
    "integrity": ["check_paper_integrity", "repair_passages"],
    "qf_candidates": ["questions_from_papers"],
    "qf_gold": ["gold_from_passages"],
    "validated": ["blind_answer", "compare_coverage", "judge_gold", "closed_book", "repair_gold"],
}
REUSE_EVENTS = ("reused", "resumed", "migrated")
DEFAULT_TOTAL_BUDGET = 2_000_000     # new tokens per collection; a full 28-candidate run needs about 1.3M


def _save(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def _seconds(cfg: Config) -> dict[str, float]:
    out: dict[str, float] = {}
    for e in cfg.events:
        if e["event"] in ("done", "failed"):
            out[e["stage"]] = round(out.get(e["stage"], 0) + e.get("seconds", 0), 1)
    return out


def code_version() -> dict:
    """Which code made a run. kgbench may be uncommitted, so besides git (describe, commit, dirty flag) the manifest
    holds a hash over every kgbench source file and prompt: the same hash means the same code and prompts."""
    here = Path(__file__).parent
    files = sorted([p for g in ("*.py", "prompts/*.md", "ontology/*.*") for p in here.glob(g) if p.is_file()],
                   key=lambda p: p.as_posix())
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(here).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")

    def git(*args: str) -> str | None:
        try:
            r = subprocess.run(["git", "-C", str(here), *args], capture_output=True, text=True, timeout=20)
            return r.stdout.strip() or None if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    return {"git_describe": git("describe", "--always", "--dirty", "--tags"), "git_commit": git("rev-parse", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain", "--", ".")),
            "source_sha256": h.hexdigest()[:16], "source_files": len(files)}


def _base_manifest(idea: dict, cfg: Config, t0: float, status: str) -> dict:
    return {"synthetic": True, "status": status, "model": cfg.model, "prompts": prompt_versions(),
            "code_version": code_version(), "settings": {k: getattr(cfg, k) for k in SETTINGS}, "options": idea.get("options") or {},
            "seconds": round(time.time() - t0, 1), "seconds_by_stage": _seconds(cfg),
            "usage_by_stage": usage_by_stage(cfg.log), "usage_by_question": usage_by_question(cfg.log),
            "usage_total": usage_totals(cfg.log),
            "tokens_before_this_run": cfg.spent_before,      # recorded by earlier runs into this folder (resume)
            "tokens_collection_total": cfg.spent_before + sum(cfg.spent.values()),
            "calls": {"total": sum("prompt" in r for r in cfg.log),
                      "new": sum("prompt" in r and not r.get("cached") for r in cfg.log),
                      "failed_attempts": sum("prompt" in r and not r["ok"] for r in cfg.log)},
            "reuse": [e for e in cfg.events if e["event"] in REUSE_EVENTS]}


def _counts(study: dict, integrity_report: dict | None, val: dict, kept: list, priv: Path) -> dict:
    rejected = [q for q in val["questions"] if q.get("status") == "rejected"]
    wr = priv / "world_review.json"
    world = json.loads(wr.read_text(encoding="utf-8")) if wr.exists() else {"issues": []}
    return {"propositions_by_type": dict(Counter(p["type"] for p in study["propositions"])),
            "designs": len(study["designs"]), "measurements": len(study["measurements"]),
            "descriptive_tables": len(study.get("tables") or []),
            "links_by_kind": dict(Counter(x["kind"] for x in study["links"])),
            "world_review_issues": len(world["issues"]),
            "world_review_resolved": sum(bool(i.get("resolved")) for i in world["issues"]),
            "integrity": integrity.counts(integrity_report) if integrity_report else None,
            "questions_kept_by_category": dict(Counter(q["category"] for q in kept)),
            "questions_kept": len(kept),
            "questions_validated_kept": sum(q.get("status") == "kept" for q in val["questions"]),
            "questions_retained_not_released": [q["id"] for q in val["questions"] if q.get("status") == "kept"
                                                and q["id"] not in {k["id"] for k in kept}],
            "questions_rejected_by_reason": dict(Counter((q.get("reasons") or ["unspecified"])[0].split(":")[0]
                                                         for q in rejected)),
            "review_queue": len(val.get("review_queue", []))}


DEVELOPMENT_NOTE = ("\nDevelopment artifact: at least one paper keeps a material defect that the bounded repairs did not "
                    "resolve. This collection is not a verified benchmark.\n")


def _issue_records(rec: dict, ids: list[str]) -> list[dict]:
    """The recorded issues behind the ids of `remaining` (a Python check failure has no record: its text is kept)."""
    every = rec["issues"] + rec["recheck_issues"] + ((rec.get("correction") or {}).get("recheck_issues") or [])
    by = {i.get("id"): i for i in every}
    return [{k: by[x].get(k) for k in ("id", "kind", "severity", "origin", "passages", "detail")} if x in by
            else {"id": x, "kind": "python_check", "detail": x} for x in ids]


CURATED_README = ("# Curated integration fixture run\n\nManually curated test data "
                  "(see the fixture README). Not an automatically generated collection.\n")


def gold_evidence_ids(gold: list[dict]) -> set[str]:
    """Every evidence id a gold list cites: required propositions, essential qualifications and optional context;
    inner list = AND, outer list = OR, so every id of every alternative set counts."""
    return {i for x in gold
            for p in (x.get("required_propositions") or []) + list(x.get("essential_qualifications") or [])
            + list(x.get("optional_context") or [])
            for s in p.get("evidence_sets") or [] for i in s}


def prune_ledger(full_ledger: dict, gold: list[dict]) -> dict:
    """The ledger restricted to the evidence the released gold cites. A cited id that the full ledger lacks is an
    error (it would fail the audit later), not something to drop silently."""
    used = gold_evidence_ids(gold)
    if missing := sorted(used - {e["id"] for e in full_ledger["evidence"]}):
        raise StageError("ledger", f"gold cites evidence ids the ledger does not hold: {missing}", {"missing": missing})
    return {**full_ledger, "evidence": [e for e in full_ledger["evidence"] if e["id"] in used],
            "refs": {k: v for k, v in full_ledger["refs"].items() if v in used}}


def canonical_ids(cands: list, gold: list, val: dict, ledger: dict) -> tuple[list, list, dict, dict]:
    """Evidence ids E001.. in the order of (paper, passage number), not in creation order. The gold repair runs in
    parallel and adds records in completion order, so raw ids can differ between identical reruns; this renumbers
    every id in the ledger, gold and validation by what the record IS. Idempotent; old runs stay readable (ids are
    opaque). Ledgers without a passage map (full-annotation mode) are returned unchanged."""
    ev = ledger.get("evidence") or []
    if not ev or any(not e.get("passage") for e in ev):
        return cands, gold, val, ledger
    key = lambda e: (e["paper_id"], int(re.sub(r"\D", "", e["passage"]) or 0), e["passage"], e["start"])  # noqa: E731
    new = {e["id"]: f"E{n:03d}" for n, e in enumerate(sorted(ev, key=key), 1)}
    if all(a == b for a, b in new.items()):
        return cands, gold, val, ledger
    pat = re.compile(r"\bE\d{3}\b")

    def walk(x):
        if isinstance(x, str):
            return pat.sub(lambda m: new.get(m.group(), m.group()), x)
        if isinstance(x, list):
            return [walk(i) for i in x]
        if isinstance(x, dict):
            return {walk(k): walk(v) for k, v in x.items()}
        return x
    led = walk(ledger)
    led["evidence"] = sorted(led["evidence"], key=lambda e: e["id"])
    led["refs"] = dict(sorted(led["refs"].items(), key=lambda kv: kv[1]))
    return walk(cands), walk(gold), walk(val), led


def _question_first(run: Callable, texts: dict, study: dict, opts: dict, cfg: Config,
                    cands: list | None = None) -> tuple[list, list, dict, dict, dict]:
    """The question-first stages shared by the full run and the curated-fixture run: candidate questions from the
    papers (or the `cands` given) -> semantic gold with passage choices (Python builds the evidence records) ->
    blind validation -> select. Returns (candidates, gold, validated, selection, ledger of the cited evidence)."""
    if cands is None:
        cands = run("qf_candidates", {"papers": texts, "study": study, "n": cfg.n_candidates, **({"options": opts} if opts else {})},
                    lambda: benchmark.generate_questions_qf(texts, study, opts, cfg))
    gq = run("qf_gold", {"candidates": cands, "papers": texts, "study": study},
             lambda: benchmark.generate_gold_qf(cands, texts, study, cfg))
    cands = benchmark.apply_revisions(cands, gq["revisions"])        # the gold call reviewed each question
    gold, full_ledger = gq["gold"], gq["ledger"]
    val = run("validated", {"papers": texts, "candidates": cands, "gold": gold, "ledger": full_ledger},
              lambda: validation.validate_benchmark(texts, cands, gold, full_ledger, cfg))
    return _select_qf(cands, gold, gq, val, cfg)


def _select_qf(cands: list, gold: list, gq: dict, val: dict, cfg: Config) -> tuple[list, list, dict, dict, dict]:
    """Everything after the validated stage; pure Python (no model call), so a saved run can be re-exported."""
    full_ledger = val.get("ledger", gq["ledger"])          # the one gold repair may have added evidence records
    for row in val["questions"]:          # gold that Haiku could not write, or found unanswerable
        d = next((x for x in gq["dropped"] if x["question"] == row["id"]), None)
        if d and row["status"] == "rejected":
            row["reasons"] = ["no_valid_gold: " + "; ".join(d["why"])]
    cands, gold, val, full_ledger = canonical_ids(cands, gold, val, full_ledger)
    q, g = benchmark.select(val["questions"], val["gold"], cfg.n_questions)
    return cands, gold, val, {"questions": q, "gold": g}, prune_ledger(full_ledger, g)


def reexport(src: Path, dst: Path, n_questions: int = 20, min_kept: int = 8) -> dict:
    """Write a NEW collection folder from the saved stage records of `src` (private/stages: qf_gold, validated,
    plus study and the public papers). No model call is possible (the ask function raises); `src` is read only.
    Used to rebuild an export after an export-code fix. Manifest: `reexport_of` names the source."""
    src, load = Path(src), lambda n: json.loads((Path(src) / "private" / n).read_text(encoding="utf-8"))  # noqa: E731
    stage = lambda n: load(f"stages/{n}.json")["value"]  # noqa: E731

    def no_calls(*a, **k):
        raise RuntimeError("reexport makes no model calls")
    cfg = Config(out=dst, ask=no_calls, n_questions=n_questions, min_kept=min_kept)
    study, gq, val = load("study.json"), stage("qf_gold"), stage("validated")
    texts = {pid: (src / "public" / "papers" / papers_.filename(pid)).read_text(encoding="utf-8") for pid in load("ledger.json")["documents"]}
    cands = benchmark.apply_revisions(stage("qf_candidates"), gq["revisions"])
    idea, t0 = {"text": f"re-export of {src.name}", "options": {}}, time.time()
    cands, gold, val, sel, ledger = _select_qf(cands, gq["gold"], gq, val, cfg)
    extra = {"reexport_of": str(src), **({"curated_fixture": True} if load("manifest.json").get("curated_fixture") else {})}
    m = _write_outputs(idea, cfg, t0, study, load("briefs.json"), texts, ledger, cands, gold, val, sel, extra=extra)
    if m.get("curated_fixture"):
        _save(cfg.out / "public" / "README.md", CURATED_README)
    return m

def relocate_ledger(ledger: dict, old: dict[str, str], new: dict[str, str],
                    moved: dict[str, dict]) -> tuple[dict, set[str], set[str]]:
    """The evidence ledger after papers were corrected in place: every record of a changed paper gets its new span,
    passage id, document hash and version. A record whose quote still stands is found again by its text (the
    occurrence nearest to where it was). A record that quoted a corrected sentence takes the corrected sentence as
    its quote (`moved[paper]` = {old span: new span}). Returns (ledger, ids whose quote changed, ids whose sentence
    was removed; those records are dropped)."""
    led = json.loads(json.dumps(ledger))
    changed, lost, keep = set(), set(), []
    for e in led["evidence"]:
        pid = e["paper_id"]
        if old[pid] == new[pid]:
            keep.append(e)
            continue
        text = new[pid]
        hits = [m.start() for m in re.finditer(re.escape(e["quote"]), text)]
        if hits:
            a = min(hits, key=lambda h: abs(h - e["start"]))
            b = a + len(e["quote"])
        else:
            a, b = (moved.get(pid) or {}).get((e["start"], e["end"]), (0, 0))
            (changed if b > a else lost).add(e["id"])
            if b <= a:
                continue
        inside = [x for x in papers_.passages(text) if x["start"] <= a and b <= x["end"]]
        if not inside:
            lost.add(e["id"])
            changed.discard(e["id"])
            continue
        keep.append({**e, "start": a, "end": b, "quote": text[a:b], "passage": inside[0]["id"], "section": inside[0]["section"],
                     "sha256": sha(text), "doc_version": papers_.doc_version(text)})
    led["evidence"] = keep
    led["refs"] = {f"{e['paper_id']}:{e['passage']}": e["id"] for e in keep if e.get("passage")}
    for pid, text in new.items():
        if pid in led["documents"] and old[pid] != text:
            led["documents"][pid] |= {"sha256": sha(text), "chars": len(text), "version": papers_.doc_version(text)}
    return led, changed, lost


def _after_correction(val: dict, ledger: dict, changed: set[str], lost: set[str]) -> dict:
    """Validation results for the corrected papers, with no model call. A question whose required proposition or
    essential qualification cites a corrected or removed sentence was validated against the old wording: it goes to
    the review queue. Optional context (never scored) keeps a corrected quote and drops a removed one."""
    val = json.loads(json.dumps({**val, "ledger": ledger}))
    hit = lambda items: any(i in changed | lost for x in items or [] for s in x["evidence_sets"] for i in s)   # noqa: E731
    rows = {q["id"]: q for q in val["questions"]}
    for g in val["gold"]:
        q = rows[g["question_id"]]
        if hit(g["required_propositions"]) or hit(g.get("essential_qualifications")):
            why = "evidence_changed: a cited sentence was corrected after validation"
            if q["status"] == "kept":
                q |= {"status": "needs_review", "reasons": [why]}
                val["review_queue"] = val.get("review_queue", []) + [{"question_id": q["id"], "question": q["question"],
                                                                      "category": q["category"], "why": why}]
        elif hit(g.get("optional_context")):
            q["flags"] = q.get("flags", []) + ["optional_evidence_corrected"]
        for x in g.get("optional_context") or []:
            x["evidence_sets"] = [s for s in ([i for i in s if i not in lost] for s in x["evidence_sets"]) if s]
        g["optional_context"] = [x for x in g.get("optional_context") or [] if x["evidence_sets"]]
    return val


def correct_run(src: Path, dst: Path, picks: dict[str, list[str]], cfg: Config) -> dict:
    """A NEW collection folder from the saved stages of `src`, with a sentence-level correction of the integrity
    issues named by `picks` ({paper id: [passage ids]}); `src` is read only. One correction call and one recheck call
    per paper; nothing else is generated again. The ledger is relocated to the corrected text, questions whose scored
    evidence changed go to the review queue, and the release gate (audit) runs as usual."""
    src, t0 = Path(src), time.time()
    load = lambda n: json.loads((src / "private" / n).read_text(encoding="utf-8"))           # noqa: E731
    stage = lambda n: load(f"stages/{n}.json")["value"]                                       # noqa: E731
    study, briefs, integ, gq, val = load("study.json"), load("briefs.json"), stage("integrity"), stage("qf_gold"), stage("validated")
    old, report = integ["papers"], integ["report"]
    new, moved = dict(old), {}
    for pid, ids in picks.items():
        new[pid], report[pid], moved[pid] = integrity.correct_recorded(pid, old, study, briefs[pid], report[pid], ids, cfg)
    _save(cfg.out / "private" / "integrity.json", report)
    for f in ("idea.json", "world_review.json"):                     # the records that do not change come along
        if (src / "private" / f).exists():
            _save(cfg.out / "private" / f, load(f))
    ledger, changed, lost = relocate_ledger(val.get("ledger", gq["ledger"]), old, new, moved)
    val = _after_correction(val, ledger, changed, lost)
    cands = benchmark.apply_revisions(stage("qf_candidates"), gq["revisions"])
    cands, gold, val, sel, ledger = _select_qf(cands, gq["gold"], gq, val, cfg)
    extra = {"corrected_from": str(src), "corrected": {pid: report[pid]["correction"] for pid in picks},
             "evidence_relocated": {"quote_changed": sorted(changed), "removed": sorted(lost)}}
    return _write_outputs(load("idea.json"), cfg, t0, study, briefs, new, ledger, cands, gold, val, sel,
                          integrity_report=report, extra=extra)


def generate_collection(idea: dict, cfg: Config) -> dict:
    t0 = time.time()
    priv = cfg.out / "private"
    opts = idea.get("options") or {}
    state: dict = {"stage": None, "artifacts": {}}

    def run(name: str, inputs: dict, make: Callable[[], Any]) -> Any:
        state["stage"] = name
        out = cached(cfg, name, inputs, make, prompts=STAGE_PROMPTS[name])
        state["artifacts"][name] = f"private/stages/{name}.json"
        return out

    try:
        _save(priv / "idea.json", idea)
        study = run("world", {"idea": idea, "n_papers": cfg.n_papers}, lambda: study_.build_world(idea, cfg))
        briefs = run("briefs", {"study": study, "options": opts}, lambda: papers_.build_briefs(study, opts))
        texts = run("papers", {"briefs": briefs, "study": study}, lambda: papers_.generate_papers(briefs, study, cfg))
        ck = run("integrity", {"papers": texts, "study": study, "briefs": briefs},
                 lambda: integrity.check_integrity(texts, study, briefs, cfg))
        texts, report = ck["papers"], ck["report"]
        cands, gold, val, sel, ledger = _question_first(run, texts, study, opts, cfg)
        state["stage"] = "write"
        return _write_outputs(idea, cfg, t0, study, briefs, texts, ledger, cands, gold, val, sel, integrity_report=report)
    except Exception as e:
        m = {**_base_manifest(idea, cfg, t0, "failed"), "failed_stage": state["stage"],
             "error": f"{type(e).__name__}: {e}", "events": cfg.events, "artifacts": state["artifacts"]}
        for f in ("world_review.json", "integrity.json"):
            if (priv / f).exists():
                m["artifacts"][f] = f"private/{f}"
        if isinstance(e, StageError) and e.details is not None:
            _save(priv / "failure_details.json", e.details)
            m["artifacts"]["failure_details"] = "private/failure_details.json"
        _save(priv / "manifest.json", m)
        _save(priv / "calls_log.json", cfg.log)
        raise


def generate_downstream(fixture: Path, cfg: Config, keep_candidates: bool = False) -> dict:
    """Test-only entry point for human-approved papers (CONTRACT 6b): candidate questions -> semantic gold with
    passage choices (Python builds the evidence records) -> blind validation -> select. No study or paper repair
    and no full annotation. Input: a fixture folder holding study.json and papers.json (a plan.json beside them is ignored). Briefs are
    rebuilt by Python only for the deterministic paper check. The manifest is marked `"curated_fixture": true`:
    such a run tests the downstream stages and is never an automatically generated collection."""
    load = lambda n: json.loads((Path(fixture) / f"{n}.json").read_text(encoding="utf-8"))  # noqa: E731
    study, texts = load("study"), load("papers")
    if problems := study_.validate_study(study):
        raise StageError("fixture", "fixture study does not pass validate_study", {"problems": problems})
    idea = {"text": f"curated fixture {Path(fixture).name}", "options": {}}
    t0, state = time.time(), {"stage": None, "artifacts": {}}

    def run(name, inputs, make):
        state["stage"] = name
        out = cached(cfg, name, inputs, make, prompts=STAGE_PROMPTS[name])
        state["artifacts"][name] = f"private/stages/{name}.json"
        return out
    try:
        briefs = papers_.build_briefs(study, {})
        bad = {pid: papers_.check_paper(md, briefs[pid], study) for pid, md in texts.items()}
        if any(bad.values()):
            raise StageError("fixture", "fixture papers fail check_paper", {"problems": bad})
        old = previous(cfg, "qf_candidates") if keep_candidates else None
        if old:
            cfg.event("qf_candidates", "reused_explicitly", reason="keep_candidates: the fixture's 22 questions are reviewed, "
                      "not regenerated")
        cands, gold, val, sel, ledger = _question_first(run, texts, study, {}, cfg, cands=old or None)
        m = _write_outputs(idea, cfg, t0, study, briefs, texts, ledger, cands, gold, val, sel,
                           extra={"curated_fixture": True})
    except Exception as e:
        m = {**_base_manifest(idea, cfg, t0, "failed"), "curated_fixture": True, "failed_stage": state["stage"],
             "error": f"{type(e).__name__}: {e}", "events": cfg.events, "artifacts": state["artifacts"]}
        if isinstance(e, StageError) and e.details is not None:
            _save(cfg.out / "private" / "failure_details.json", e.details)
        _save(cfg.out / "private" / "manifest.json", m)
        _save(cfg.out / "private" / "calls_log.json", cfg.log)
        raise
    m["curated_fixture"] = True
    _save(cfg.out / "private" / "manifest.json", m)
    _save(cfg.out / "public" / "README.md", CURATED_README)
    return m


def _write_outputs(idea, cfg, t0, study, briefs, texts, ledger, cands, gold, val, sel, integrity_report=None, extra=None) -> dict:
    priv, pub = cfg.out / "private", cfg.out / "public"
    for pid, md in texts.items():
        _save(pub / "papers" / papers_.filename(pid), md)
    _save(pub / "questions.json", validation.public_questions(sel["questions"]))
    open_defects = integrity.unresolved(integrity_report)
    _save(pub / "README.md", "# Synthetic collection\n\nAll papers and questions here are synthetic, generated "
          f"with {cfg.model} for benchmark research. They are not real publications.\n\n"
          "Answer each question from the papers in this collection: ground every statement in them and say "
          "so when they do not settle it. General knowledge is not evidence here.\n"
          + (DEVELOPMENT_NOTE if open_defects else ""))
    if leaks := validation.check_public(pub, sel["gold"]):
        raise StageError("public", f"public files leak private information: {leaks}", {"problems": leaks})
    _save(priv / "study.json", study)
    _save(priv / "study.ttl", study_.to_ttl(study))
    _save(priv / "briefs.json", briefs)
    _save(priv / "ledger.json", ledger)
    _save(priv / "gold.json", sel["gold"])
    _save(priv / "validated.json", {"questions": val["questions"], "gold": val["gold"]})
    _save(priv / "validation.json", val["report"])
    _save(priv / "validation.md", validation.report_md(val["report"], cands, gold))
    _save(priv / "review_queue.json", val.get("review_queue", []))
    status = "ok" if len(sel["questions"]) >= cfg.min_kept else "insufficient_questions"
    m = {**_base_manifest(idea, cfg, t0, status), "counts": _counts(study, integrity_report, val, sel["questions"], priv),
         "documents": {pid: sha(md) for pid, md in texts.items()}, **(extra or {})}
    if open_defects:                             # finished, but never released as a verified benchmark
        m |= {"status": "development_only", "unresolved_integrity": [
            {"paper": pid, **i} for pid, ids in open_defects.items() for i in _issue_records(integrity_report[pid], ids)]}
    _save(priv / "manifest.json", m)
    _save(priv / "calls_log.json", cfg.log)
    try:
        failed = [c["name"] for c in audit_.audit(cfg.out)["checks"] if c["status"] != "pass"]   # release gate
    except Exception as e:                       # an audit that cannot run is not a pass
        failed = [f"audit_error: {type(e).__name__}: {e}"[:200]]
    m["integrity"] = "fail" if failed else "pass"
    if failed:
        m["integrity_failed_checks"] = failed
        if m["status"] == "ok":
            m["status"] = "integrity_failed"        # never "ok" (= verified, released) while an audit check fails
    _save(priv / "manifest.json", m)
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea", help="research idea (full generation)")
    ap.add_argument("--fixture", help="folder with study/papers.json: run only the downstream stages")
    ap.add_argument("--correct", help="run folder: write to --out a copy with a sentence-level correction of --issues")
    ap.add_argument("--issues", default="{}", help='with --correct: JSON {paper id: [passage ids]}, e.g. \'{"PaperA": ["P085"]}\'')
    ap.add_argument("--options", default="{}", help='JSON object of user wishes, e.g. \'{"citation_errors": 1}\'')
    ap.add_argument("--out", required=True)
    ap.add_argument("--papers", type=int, default=3)
    ap.add_argument("--questions", type=int, default=20)
    ap.add_argument("--candidates", type=int, default=28)
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--keep-candidates", action="store_true", help="with --fixture: reuse the saved candidate questions")
    ap.add_argument("--total-budget", type=int, default=DEFAULT_TOTAL_BUDGET,
                    help="max new tokens (in + out) for the whole collection, earlier runs into --out included")
    ap.add_argument("--budgets", default="{}", help='JSON: stage prefix -> max new tokens, e.g. \'{"blind": 400000}\'')
    a = ap.parse_args()
    options = json.loads(a.options)
    if not isinstance(options, dict):
        raise SystemExit("--options must be a JSON object")
    cfg = Config(out=Path(a.out), n_papers=a.papers, n_questions=a.questions, n_candidates=a.candidates,
                 workers=a.workers, budgets=json.loads(a.budgets), total_budget=a.total_budget)
    if a.correct:
        m = correct_run(Path(a.correct), cfg.out, json.loads(a.issues), cfg)
    elif a.fixture:
        m = generate_downstream(Path(a.fixture), cfg, a.keep_candidates)
    elif a.idea:
        m = generate_collection({"text": a.idea, "options": options}, cfg)
    else:
        raise SystemExit("give --idea, --fixture or --correct")
    print(json.dumps({k: m[k] for k in ("status", "seconds", "calls", "usage_by_stage", "counts", "reuse")}, indent=1))


if __name__ == "__main__":
    main()
