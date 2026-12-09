"""Generate one synthetic collection (CONTRACT section 8):
plan -> study -> briefs -> papers -> ledger -> candidates -> gold -> validated -> select.

    uv run python -m paperfactory.kgbench.generate --idea "..." --options '{"citation_errors": 1}' \
        --out ../../runs/kgbench/collection_001

Every stage runs through `llm.cached` with all upstream values as inputs and only its own prompts in the key. On any
exception a manifest with status "failed" (failed stage, error, events, calls, usage, artifacts so far) is written
and the error re-raised.

Reuse (CONTRACT 8.2): when the folder holds an earlier run of the same idea, compatible artifacts are reused
instead of regenerated: the plan is migrated (title prefix, promises), the study is resumed and re-checked, and a
paper is reused when its brief is unchanged (or changed only in table labels, which Python re-renders) and every
paper it cites was reused. Every reuse is logged as an event and listed in the manifest.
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

from paperfactory.kgbench import annotations, audit as audit_, benchmark, papers as papers_, study as study_, validation
from paperfactory.kgbench.llm import (Config, StageError, cached, previous, prompt_versions, sha, usage_by_question,
                                       usage_by_stage, usage_totals)

SETTINGS = ("workers", "retries", "repair_rounds", "paper_repair_rounds", "n_papers", "n_questions", "n_candidates",
            "min_kept", "retries_by_stage", "budgets", "total_budget")
STAGE_PROMPTS = {
    "plan": ["plan_study", "add_promises"],
    "study": ["generate_knowledge", "review_study", "repair_study"],
    "briefs": [],
    "papers": ["write_paper"],
    "ledger": ["verify_paper", "check_support", "classify_claims", "repair_passages"],
    "candidates": ["generate_questions"],
    "gold": ["generate_gold"],
    "validated": ["blind_answer", "compare_coverage", "judge_gold", "closed_book", "repair_gold"],
    "select": [],
    "qf_candidates": ["questions_from_papers"],
    "qf_gold": ["gold_from_passages"],
}
REUSE_EVENTS = ("reused", "resumed", "migrated")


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
            "calls": {"total": sum("prompt" in r for r in cfg.log),
                      "new": sum("prompt" in r and not r.get("cached") for r in cfg.log),
                      "failed_attempts": sum("prompt" in r and not r["ok"] for r in cfg.log)},
            "reuse": [e for e in cfg.events if e["event"] in REUSE_EVENTS]}


def _counts(study: dict, ledger: dict, val: dict, kept: list, priv: Path) -> dict:
    minor = priv / "study_repair" / "minor.json"
    rejected = [q for q in val["questions"] if q.get("status") == "rejected"]
    return {"propositions_by_type": dict(Counter(p["type"] for p in study["propositions"])),
            "designs": len(study["designs"]), "measurements": len(study["measurements"]),
            "links_by_kind": dict(Counter(x["kind"] for x in study["links"])),
            "occurrences": len(ledger["occurrences"]),
            "occurrences_verified": sum(bool(o.get("verified")) for o in ledger["occurrences"]),
            "occurrences_by_state": dict(Counter(f"{'required' if o.get('required') else 'optional'}:{o.get('state')}"
                                                 for o in ledger["occurrences"])),
            "questions_kept_by_category": dict(Counter(q["category"] for q in kept)),
            "questions_kept": len(kept),
            "questions_validated_kept": sum(q.get("status") == "kept" for q in val["questions"]),
            "questions_retained_not_released": [q["id"] for q in val["questions"] if q.get("status") == "kept"
                                                and q["id"] not in {k["id"] for k in kept}],
            "questions_rejected_by_reason": dict(Counter((q.get("reasons") or ["unspecified"])[0].split(":")[0]
                                                         for q in rejected)),
            "review_queue": len(val.get("review_queue", [])),
            "minor_study_issues": len(json.loads(minor.read_text())) if minor.exists() else 0}


def _best_working_study(priv: Path) -> dict | None:
    """After a failed study stage, its best accepted working version (study_repair/best.json) is the resume
    point, so accepted repairs are not lost."""
    man, best = priv / "manifest.json", priv / "study_repair" / "best.json"
    if not (man.exists() and best.exists()):
        return None
    m = json.loads(man.read_text(encoding="utf-8"))
    return json.loads(best.read_text(encoding="utf-8"))["study"] if m.get("failed_stage") == "study" else None


def _make_plan(idea: dict, old_idea: Any, old_plan: Any, cfg: Config) -> dict:
    """Reuse an earlier plan of the same idea through the explicit migration, if it then passes check_plan."""
    if old_idea == idea and isinstance(old_plan, dict) and isinstance(old_plan.get("papers"), list):
        new, notes = study_.migrate_plan(old_plan, cfg)
        if not study_.check_plan(new, cfg.n_papers):
            cfg.event("plan", "migrated", notes=notes)
            return new
        cfg.event("plan", "migration_rejected", fails=study_.check_plan(new, cfg.n_papers))
    return study_.plan_study(idea, cfg)


def _renames(old_plan: Any, plan: dict) -> dict[str, str]:
    """Old title -> new title for papers whose title the plan migration changed."""
    if not isinstance(old_plan, dict):
        return {}
    old = {p["id"]: p["title"] for p in old_plan.get("papers", []) if isinstance(p, dict)}
    return {old[p["id"]]: p["title"] for p in plan["papers"] if p["id"] in old and old[p["id"]] != p["title"]}


def _old_papers(prev: dict, renames: dict[str, str]) -> dict | None:
    """Earlier briefs and papers with migrated titles applied (deterministic text replacement)."""
    b, t = prev.get("briefs"), prev.get("papers")
    if not isinstance(b, dict) or not isinstance(t, dict):
        return None
    bj, t = json.dumps(b, ensure_ascii=False), dict(t)
    for old, new in renames.items():
        bj = bj.replace(json.dumps(old, ensure_ascii=False)[1:-1], json.dumps(new, ensure_ascii=False)[1:-1])
        t = {k: v.replace(old, new) for k, v in t.items()}
    return {"briefs": json.loads(bj), "papers": t}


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


def _question_first(run: Callable, texts: dict, study: dict, plan: dict, opts: dict, cfg: Config,
                    cands: list | None = None) -> tuple[list, list, dict, dict, dict]:
    """The question-first stages shared by the full run and the curated-fixture run: candidate questions from the
    papers (or the `cands` given) -> semantic gold with passage choices (Python builds the evidence records) ->
    blind validation -> select. Returns (candidates, gold, validated, selection, ledger of the cited evidence)."""
    if cands is None:
        cands = run("qf_candidates", {"papers": texts, "study": study, "plan": plan, "n": cfg.n_candidates, **({"options": opts} if opts else {})},
                    lambda: benchmark.generate_questions_qf(texts, study, plan, opts, cfg))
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
    plus plan, study and the public papers). No model call is possible (the ask function raises); `src` is read only.
    Used to rebuild an export after an export-code fix. Manifest: `reexport_of` names the source."""
    src, load = Path(src), lambda n: json.loads((Path(src) / "private" / n).read_text(encoding="utf-8"))  # noqa: E731
    stage = lambda n: load(f"stages/{n}.json")["value"]  # noqa: E731

    def no_calls(*a, **k):
        raise RuntimeError("reexport makes no model calls")
    cfg = Config(out=dst, ask=no_calls, n_questions=n_questions, min_kept=min_kept)
    plan, study, gq, val = load("plan.json"), load("study.json"), stage("qf_gold"), stage("validated")
    texts = {pid: (src / "public" / "papers" / papers_.filename(pid)).read_text(encoding="utf-8") for pid in load("ledger.json")["documents"]}
    cands = benchmark.apply_revisions(stage("qf_candidates"), gq["revisions"])
    idea, t0 = {"text": f"re-export of {src.name}", "options": {}}, time.time()
    cands, gold, val, sel, ledger = _select_qf(cands, gq["gold"], gq, val, cfg)
    extra = {"reexport_of": str(src), **({"curated_fixture": True} if load("manifest.json").get("curated_fixture") else {})}
    m = _write_outputs(idea, cfg, t0, plan, study, load("briefs.json"), texts, ledger, cands, gold, val, sel, extra=extra)
    if m.get("curated_fixture"):
        _save(cfg.out / "public" / "README.md", CURATED_README)
    return m

def generate_collection(idea: dict, cfg: Config, question_first: bool = False) -> dict:
    t0 = time.time()
    priv = cfg.out / "private"
    opts = idea.get("options") or {}
    state: dict = {"stage": None, "artifacts": {}}
    prev = {k: previous(cfg, k) for k in ("plan", "study", "briefs", "papers")}
    best = _best_working_study(priv)
    if best is not None:
        prev["study"] = best
        cfg.event("study", "resume_point", source="private/study_repair/best.json of the failed study stage")
    old_idea = json.loads((priv / "idea.json").read_text(encoding="utf-8")) if (priv / "idea.json").exists() else None

    def run(name: str, inputs: dict, make: Callable[[], Any]) -> Any:
        state["stage"] = name
        out = cached(cfg, name, inputs, make, prompts=STAGE_PROMPTS[name])
        state["artifacts"][name] = f"private/stages/{name}.json"
        return out

    try:
        _save(priv / "idea.json", idea)
        plan = run("plan", {"idea": idea, "n_papers": cfg.n_papers},
                   lambda: _make_plan(idea, old_idea, prev["plan"], cfg))
        same = old_idea == idea
        study = run("study", {"plan": plan, "options": opts, "repair_rounds": cfg.repair_rounds},
                    lambda: study_.build_study(plan, opts, cfg, previous=prev["study"] if same else None))
        briefs = run("briefs", {"study": study, "options": opts}, lambda: papers_.build_briefs(study, opts))
        old = _old_papers(prev, _renames(prev["plan"], plan)) if same else None
        texts = run("papers", {"briefs": briefs, "study": study},
                    lambda: papers_.generate_papers(briefs, study, cfg, previous=old))

        def annotate() -> dict:
            p, led = annotations.annotate(texts, study, briefs, cfg)
            if problems := annotations.check_ledger(led, p):
                raise StageError("ledger", f"ledger invariant broken: {problems}", {"problems": problems})
            return {"papers": p, "ledger": led}

        ann = run("ledger", {"papers": texts, "study": study, "briefs": briefs, "rounds": cfg.paper_repair_rounds},
                  annotate)
        texts, ledger = ann["papers"], ann["ledger"]
        if question_first:        # the ledger above is the corpus-integrity check; questions come from the papers
            cands, gold, val, sel, qf_ledger = _question_first(run, texts, study, plan, opts, cfg)
            state["stage"] = "write"
            return _write_outputs(idea, cfg, t0, plan, study, briefs, texts, qf_ledger, cands, gold, val, sel,
                                  integrity=ledger)
        cands = run("candidates", {"papers": texts, "ledger": ledger, "study": study, "plan": plan, "options": opts,
                                   "n": cfg.n_candidates},
                    lambda: benchmark.generate_questions(texts, ledger, study, plan, opts, cfg))
        gold = run("gold", {"candidates": cands, "papers": texts, "ledger": ledger},
                   lambda: benchmark.generate_gold(cands, texts, ledger, cfg))
        val = run("validated", {"papers": texts, "candidates": cands, "gold": gold, "ledger": ledger},
                  lambda: validation.validate_benchmark(texts, cands, gold, ledger, cfg))

        def select() -> dict:
            q, g = benchmark.select(val["questions"], val["gold"], cfg.n_questions)
            return {"questions": q, "gold": g}

        sel = run("select", {"validated": val, "n": cfg.n_questions}, select)
        state["stage"] = "write"
        return _write_outputs(idea, cfg, t0, plan, study, briefs, texts, ledger, cands, gold, val, sel)
    except Exception as e:
        m = {**_base_manifest(idea, cfg, t0, "failed"), "failed_stage": state["stage"],
             "error": f"{type(e).__name__}: {e}", "events": cfg.events, "artifacts": state["artifacts"]}
        if (priv / "study_repair").exists():
            m["artifacts"]["study_repair"] = "private/study_repair/"
        if isinstance(e, StageError) and e.details is not None:
            _save(priv / "failure_details.json", e.details)
            m["artifacts"]["failure_details"] = "private/failure_details.json"
        _save(priv / "manifest.json", m)
        _save(priv / "calls_log.json", cfg.log)
        raise


def generate_downstream(fixture: Path, cfg: Config, keep_candidates: bool = False) -> dict:
    """Test-only entry point for human-approved papers (CONTRACT 6b): candidate questions -> semantic gold with
    passage choices (Python builds the evidence records) -> blind validation -> select. No study or paper repair
    and no full annotation. Input: a fixture folder holding plan.json, study.json and papers.json. Briefs are
    rebuilt by Python only for the deterministic paper check. The manifest is marked `"curated_fixture": true`:
    such a run tests the downstream stages and is never an automatically generated collection."""
    load = lambda n: json.loads((Path(fixture) / f"{n}.json").read_text(encoding="utf-8"))  # noqa: E731
    plan, study, texts = load("plan"), load("study"), load("papers")
    if problems := study_.validate_study(study, plan):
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
        cands, gold, val, sel, ledger = _question_first(run, texts, study, plan, {}, cfg, cands=old or None)
        m = _write_outputs(idea, cfg, t0, plan, study, briefs, texts, ledger, cands, gold, val, sel,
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


def _write_outputs(idea, cfg, t0, plan, study, briefs, texts, ledger, cands, gold, val, sel, integrity=None, extra=None) -> dict:
    priv, pub = cfg.out / "private", cfg.out / "public"
    for pid, md in texts.items():
        _save(pub / "papers" / papers_.filename(pid), md)
    _save(pub / "questions.json", validation.public_questions(sel["questions"]))
    _save(pub / "README.md", "# Synthetic collection\n\nAll papers and questions here are synthetic, generated "
          f"with {cfg.model} for benchmark research. They are not real publications.\n\n"
          "Answer each question from the papers in this collection: ground every statement in them and say "
          "so when they do not settle it. General knowledge is not evidence here.\n")
    if leaks := validation.check_public(pub, sel["gold"]):
        raise StageError("public", f"public files leak private information: {leaks}", {"problems": leaks})
    _save(priv / "plan.json", plan)
    _save(priv / "study.json", study)
    _save(priv / "study.ttl", study_.to_ttl(study))
    _save(priv / "briefs.json", briefs)
    _save(priv / "ledger.json", ledger)
    if integrity is not None:             # question-first full run: the corpus-integrity ledger of the papers
        _save(priv / "integrity_ledger.json", integrity)
    _save(priv / "gold.json", sel["gold"])
    _save(priv / "validated.json", {"questions": val["questions"], "gold": val["gold"]})
    _save(priv / "validation.json", val["report"])
    _save(priv / "validation.md", validation.report_md(val["report"], cands, gold))
    _save(priv / "review_queue.json", val.get("review_queue", []))
    status = "ok" if len(sel["questions"]) >= cfg.min_kept else "insufficient_questions"
    m = {**_base_manifest(idea, cfg, t0, status), "counts": _counts(study, ledger, val, sel["questions"], priv),
         "documents": {pid: sha(md) for pid, md in texts.items()}, **(extra or {})}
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
    ap.add_argument("--fixture", help="folder with plan/study/papers.json: run only the downstream stages")
    ap.add_argument("--options", default="{}", help='JSON object of user wishes, e.g. \'{"citation_errors": 1}\'')
    ap.add_argument("--out", required=True)
    ap.add_argument("--papers", type=int, default=3)
    ap.add_argument("--questions", type=int, default=20)
    ap.add_argument("--candidates", type=int, default=28)
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--question-first", action="store_true", default=True,
                    help="with --idea: questions and gold come from the checked papers (qf stages); this is the default")
    ap.add_argument("--ledger-questions", dest="question_first", action="store_false",
                    help="with --idea: the old path, questions from the verified-occurrence ledger (never completed a run)")
    ap.add_argument("--keep-candidates", action="store_true", help="with --fixture: reuse the saved candidate questions")
    ap.add_argument("--total-budget", type=int, default=None, help="max new tokens (in + out) for the whole run")
    ap.add_argument("--budgets", default="{}", help='JSON: stage prefix -> max new tokens, e.g. \'{"blind": 400000}\'')
    a = ap.parse_args()
    options = json.loads(a.options)
    if not isinstance(options, dict):
        raise SystemExit("--options must be a JSON object")
    cfg = Config(out=Path(a.out), n_papers=a.papers, n_questions=a.questions, n_candidates=a.candidates,
                 workers=a.workers, budgets=json.loads(a.budgets), total_budget=a.total_budget)
    if a.fixture:
        m = generate_downstream(Path(a.fixture), cfg, a.keep_candidates)
    elif a.idea:
        m = generate_collection({"text": a.idea, "options": options}, cfg, question_first=a.question_first)
    else:
        raise SystemExit("give --idea or --fixture")
    print(json.dumps({k: m[k] for k in ("status", "seconds", "calls", "usage_by_stage", "counts", "reuse")}, indent=1))


if __name__ == "__main__":
    main()
