"""Study repair loop against the recorded failure of pilot B round 2 (fixtures/pilot_b_r2_study/, real Haiku replies).

Each test drives the real implementation (review parsing, issue keys, alignment, acceptance, focused comparison,
fallback, resume) with the recorded study versions, ops and review replies. Only the model is replayed.
"""
import copy
import json
import shutil
from pathlib import Path

import pytest

from paperfactory.kgbench import generate, study as st
from paperfactory.kgbench.llm import Config, StageError

from .study_fixtures import Router

FX = Path(__file__).parent / "fixtures" / "pilot_b_r2_study"
REQ = {"K27": "PaperC.conceptual", "K22": "PaperC.synthesis"}      # what the recorded reports were about


def load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


def recorded(attempt: str) -> dict:
    return json.loads(load(attempt + ".json")["reply"])


def plan():
    return load("plan_stage.json")["value"]


def v(n):
    return copy.deepcopy(load(f"v{n}.json")["study"])


def with_req(reply: dict, req: str | None = None) -> dict:
    """The recorded reply with the requirement id the current prompt asks for (the recorded run predates it)."""
    out = copy.deepcopy(reply)
    for i in out["issues"]:
        if i["kind"] == "contribution_absent":
            i["requirement"] = req or next(REQ[t] for t in i["targets"] if t in REQ)
    return out


def build(tmp_path, router, **kw):
    cfg = Config(out=tmp_path / "pilot_b", ask=router, n_papers=3, retries=1, **kw)
    return st._Build(plan(), {}, cfg), cfg


def v1_blocking():
    return [st.make_issue("review", i["kind"], i["targets"], i["detail"], i.get("requirement"))
            for i in with_req(recorded("0004_study.review.1_0"))["issues"]]


# ---------------------------------------------------------------- 1. issue identity

def test_equivalent_missing_contribution_reports_get_one_key(tmp_path):
    """Round 1 reported the missing PaperC contribution against [PaperC, K27]; round 3 against [PaperC] alone.
    With the requirement id both are the same issue; the old target-based keys differed."""
    r1 = recorded("0004_study.review.1_0")["issues"][0]
    r3 = next(i for i in recorded("0008_study.review.3_0")["issues"] if i["kind"] == "contribution_absent")
    old_keys = {st.make_issue("review", i["kind"], i["targets"], i["detail"])["key"] for i in (r1, r3)}
    new_keys = {st.make_issue("review", i["kind"], i["targets"], i["detail"], "PaperC.conceptual")["key"]
                for i in (r1, r3)}
    assert len(old_keys) == 2 and new_keys == {"contribution_absent:PaperC.conceptual"}


def test_review_without_requirement_id_is_sent_back_and_parsed_with_it(tmp_path):
    raw = recorded("0004_study.review.1_0")                    # recorded reply: no requirement field
    replies = iter([raw, with_req(raw)])
    b, cfg = build(tmp_path, Router(review=lambda p: next(replies)))
    issues = st.review_study(cfg, v(1), plan(), {"K27", "K22", "PaperC"})
    assert {i["key"] for i in issues} == {"contribution_absent:PaperC.conceptual", "contribution_absent:PaperC.synthesis"}
    assert "requirement" in cfg.log[0]["fails"][0] and cfg.log[1]["ok"]


def test_requirement_ids_are_listed_for_the_reviewer():
    ids = {r["id"] for r in st.requirements(v(1))}
    assert {"PaperC.conceptual", "PaperC.qualitative", "PaperC.synthesis", "PaperC.contribution",
            "PaperB.measured"} <= ids
    items = st.review_items(v(1), {"K27"})
    assert set(items["requirements_under_review"]) == {r["id"] for r in st.requirements(v(1), {"PaperC"})}
    # the scope of the check matches what is shown: every PaperC item is in the input (under review or read-only context)
    shown = {p["id"] for p in items["propositions"] + items["context_propositions"]}
    assert {p["id"] for p in v(1)["propositions"] if p["paper"] == "PaperC"} <= shown


def test_equivalent_proposition_issue_with_other_targets_is_aligned():
    k15 = recorded("0006_study.review.2_0")["issues"][0]           # targets [K15, X2]
    first = st.make_issue("review", k15["kind"], k15["targets"], k15["detail"])
    known = {first["key"]: first}
    again = st.make_issue("review", k15["kind"], ["K15"], "same finding, reported on the statement only")
    assert st.align([again], known, {"PaperA", "PaperB", "PaperC"})[0]["key"] == first["key"]


# ---------------------------------------------------------------- 2. discovered vs introduced

def test_valid_repair_with_a_pre_existing_defect_discovered_is_accepted(tmp_path):
    """Round 2 as recorded: ops add K35/K36 to PaperC; the reviewer then finds K15 (PaperB) unsupported. K15 and X2
    were not touched, so it is a discovered pre-existing defect, not a regression (the old loop rejected this)."""
    router = Router(review=with_req(recorded("0006_study.review.2_0")))
    b, cfg = build(tmp_path, router)
    cur, blocking = v(1), v1_blocking()
    ops = load("ops_2.json")["ops"]
    new = st.apply_ops(cur, ops)
    touched = st.touched_ids(cur, ops)
    scope = touched | set(st.dependents(new, touched))
    cand = b.assess(new, scope & st.all_ids(new), blocking, "study.review.2")
    ok, why = b.accept(blocking, cand, 2, cur, touched)
    assert ok, why
    assert [i["key"] for i in b.discovered] == ["status_unsupported:K15,X2"]
    assert router.n("review") == 1                              # untouched targets: no focused comparison needed
    assert "status_unsupported:K15,X2" in {i["key"] for i in cand if i["blocking"]}   # stays open, not hidden


def _regression_ops(cur):
    v1 = copy.deepcopy(next(m for m in cur["measurements"] if m["id"] == "V1"))
    v1["value"] = 0.31                                          # now contradicts K14 ("most queries")
    k36 = {"id": "K36", "type": "Interpretation", "statement": "Collections should record every plausible reading.",
           "paper": "PaperC", "design": None, "scope": "search collections", "status": "proposed", "relations": [],
           "attributes_to": None, "about": None, "fidelity": None}
    return [{"op": "upsert", "table": "measurements", "item": v1}, {"op": "upsert", "table": "propositions", "item": k36}]


def _mismatch(targets):
    return {"issues": [{"kind": "measurement_mismatch", "targets": targets,
                        "detail": "K14 says most queries agree but V1 is 0.31."}]}


def test_repair_that_introduces_a_scientific_regression_is_rejected(tmp_path):
    seen, replies = [], iter([_mismatch(["K14", "V1"]), {"issues": []}])

    def review(p):
        seen.append(p)
        return next(replies)
    b, cfg = build(tmp_path, Router(review=review))
    cur, blocking = v(1), v1_blocking()
    ops = _regression_ops(cur)
    new = st.apply_ops(cur, ops)
    touched = st.touched_ids(cur, ops)
    cand = b.assess(new, (touched | set(st.dependents(new, touched))) & st.all_ids(new), blocking, "study.review.9")
    ok, why = b.accept(blocking, cand, 9, cur, touched)
    assert not ok and "measurement_mismatch" in why
    assert len(seen) == 2 and '"value": 0.71' in seen[1]       # the focused comparison read the OLD version


def test_reviewer_disagreement_resolved_by_focused_comparison(tmp_path):
    """The same mismatch, but the comparison review of the old version reports it too (with other targets):
    pre-existing, so the repair is accepted and the issue stays open."""
    replies = iter([_mismatch(["K14", "V1"]), _mismatch(["V1"])])
    b, cfg = build(tmp_path, Router(review=lambda p: next(replies)))
    cur, blocking = v(1), v1_blocking()
    ops = _regression_ops(cur)
    new = st.apply_ops(cur, ops)
    touched = st.touched_ids(cur, ops)
    cand = b.assess(new, (touched | set(st.dependents(new, touched))) & st.all_ids(new), blocking, "study.review.9")
    ok, why = b.accept(blocking, cand, 9, cur, touched)
    assert ok, why
    assert [i["key"] for i in b.discovered] == ["measurement_mismatch:K14,V1"]


def test_resolved_issue_reported_again_is_an_oscillation(tmp_path):
    b, cfg = build(tmp_path, Router(review={"issues": []}))
    blocking = v1_blocking()
    b.resolved = {"status_unsupported:K15,X2"}
    cand = blocking[1:] + [st.make_issue("review", "status_unsupported", ["K15", "X2"], "back again")]
    ok, why = b.accept(blocking, cand, 4, v(1), set())
    assert not ok and "reintroduced" in why


# ---------------------------------------------------------------- 3. deletion, progress, final rejection

def test_missing_contribution_is_never_fixed_by_deletion(tmp_path):
    b, cfg = build(tmp_path, Router(review={"issues": []}))
    blocking = v1_blocking()                                    # targets include K27 / K22, which deletion could hit
    with pytest.raises(StageError) as e:
        b.fallback(v(1), blocking, 3)
    assert "not removable" in str(e.value)
    assert "K27" in {p["id"] for p in v(1)["propositions"]}


def test_best_working_version_of_the_failed_stage_is_the_resume_point(tmp_path):
    priv = tmp_path / "private"
    (priv / "study_repair").mkdir(parents=True)
    shutil.copy(FX / "manifest.json", priv / "manifest.json")
    shutil.copy(FX / "best.json", priv / "study_repair" / "best.json")
    best = generate._best_working_study(priv)
    assert best == load("v1.json")["study"]
    assert not [i for i in st.validate_study(best) if i["kind"] in ("leak", "contract")]   # round-1 fixes kept
    b, cfg = build(tmp_path, Router())
    b.previous = best
    start, note = b.start()
    assert note.startswith("resumed") and {m["id"]: m["value"] for m in start["measurements"]} == \
        {m["id"]: m["value"] for m in best["measurements"]}


def test_final_rejection_when_a_blocking_requirement_remains(tmp_path):
    """Resume from v1; the reviewer keeps reporting the missing conceptual requirement; the repair adds an
    unrelated item. Bounded rounds, then the stage fails (no deletion, no downgrade)."""
    k27 = with_req({"issues": [recorded("0004_study.review.1_0")["issues"][0]]})
    unrelated = {"ops": [{"op": "upsert", "table": "propositions", "item": {
        "id": "K40", "type": "Limitation", "statement": "The case material covers one archive.", "paper": "PaperC",
        "design": None, "scope": "PaperC case", "status": "established", "relations": [], "attributes_to": None,
        "about": None, "fidelity": None}}]}
    router = Router(review=k27, repair=unrelated)
    cfg = Config(out=tmp_path / "pilot_b", ask=router, n_papers=3, retries=0, repair_rounds=2)
    with pytest.raises(StageError) as e:
        st.build_study(plan(), {}, cfg, previous=load("v1.json")["study"])
    assert "contribution_absent:PaperC.conceptual" in e.value.details["blocking"]
    assert router.n("repair") == 2
    issues = json.loads((cfg.out / "private" / "study_repair" / "issues.json").read_text())
    assert [s["state"] for s in issues["contribution_absent:PaperC.conceptual"]][-1] == "open"
