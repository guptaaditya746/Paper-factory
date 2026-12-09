import copy

import pytest
from rdflib import RDF, Graph

from paperfactory.kgbench import llm, study as st
from paperfactory.kgbench.llm import Config, StageError

from .study_fixtures import (
    Router, bad_reviewer, plan3, pick, prop, raw3, review_reply, section, study3, taxonomy_plan, taxonomy_raw,
)


def cfg_for(tmp_path, ask, **kw):
    return Config(out=tmp_path / "collection_001", ask=ask, n_papers=3, **{"retries": 1, **kw})


def keys(issues):
    return {i["key"] for i in issues}


# ---------------------------------------------------------------- vocabulary

def test_vocabulary_comes_from_the_ontology():
    assert set(st.TYPES) >= {"Definition", "Distinction", "Contribution", "Limitation", "AttributedClaim"}
    assert len(st.TYPES) == 14 and "ResearchMotivation" not in st.TYPES and "Proposition" not in st.TYPES
    assert st.STATUS == ["established", "proposed", "hypothesised", "inferred", "open", "refuted", "inconclusive"]
    assert "competesWith" in st.RELS and "investigates" not in st.RELS and len(st.RELS) == 12
    assert st.LINK_KINDS == ["extends", "refines", "replicates", "applies", "compares", "validates", "develops",
                             "synthesises", "disputes", "critiques"]
    assert st.FIDELITY == ["accurate", "overstated", "inaccurate"]


def test_no_v1_shape_names_left():
    for name in ("PAPER_KINDS", "REL_KINDS", "ENTITY_KINDS", "PROPS_PER_PAPER", "from_ttl", "project"):
        assert not hasattr(st, name)


# ---------------------------------------------------------------- plan

def test_check_plan_accepts_a_good_plan_and_needs_nothing_else():
    assert st.check_plan(plan3(), 3) == []
    p = plan3()
    p["concepts"], p["question_opportunities"] = [], []
    assert st.check_plan(p, 3) == []


@pytest.mark.parametrize("edit,needle", [
    (lambda p: p["papers"].pop(), "exactly 3"),
    (lambda p: p["papers"][1].update(year=2010), "oldest first"),
    (lambda p: p["papers"][1].update(contribution="Measures X."), "distinct"),
    (lambda p: p["papers"][1].update(id="K01"), "must not look like"),
    (lambda p: p["papers"][1].update(id="PaperA"), "unique"),
    (lambda p: p["links"][0].update(kind="cites"), "kind must be one of"),
    (lambda p: p["links"][0].update({"from": "PaperA", "to": "PaperB"}), "earlier"),
    (lambda p: p["links"].append(dict(p["links"][0])), "duplicate"),
    (lambda p: p["links"].__setitem__(slice(None), [p["links"][0]]), "connect"),
    (lambda p: p["links"][0].update(to="Nope"), "existing papers"),
])
def test_check_plan_rules(edit, needle):
    p = plan3()
    edit(p)
    assert any(needle in f for f in st.check_plan(p, 3)), st.check_plan(p, 3)


def test_plan_study_passes_options_and_checks(tmp_path):
    seen = []
    ask = Router(plan=lambda p: seen.append(p) or plan3())
    plan = st.plan_study({"text": "an idea", "options": {"citation_errors": 1}}, cfg_for(tmp_path, ask))
    assert plan["papers"][0]["role"] and '"citation_errors": 1' in seen[0] and "an idea" in seen[0]


def test_check_plan_needs_promises_and_a_final_title():
    p = plan3()
    del p["papers"][0]["promises"]
    assert any("promises must be a non-empty list" in f for f in st.check_plan(p, 3))
    p = plan3()
    p["papers"][0]["promises"] = [{"kind": "magic", "what": "x"}]
    assert any("kind (one of" in f for f in st.check_plan(p, 3))
    p = plan3()
    p["papers"][0]["promises"] *= 2
    assert any("one promise per kind" in f for f in st.check_plan(p, 3))
    p = plan3()
    p["papers"][1]["title"] = "Working title: Extending A"
    assert any("Working title" in f for f in st.check_plan(p, 3))


def test_contract_derives_required_propositions_from_promises():
    s = study3()
    c = st.contract(s, "PaperA")
    assert c["promises"][0]["met"] and c["promises"][0]["witnesses"] == ["K03"]
    assert "K03" in c["required"]
    assert {"K07"} <= set(st.contract(s, "PaperB")["required"])       # attributions are always required
    s["propositions"] = [p for p in s["propositions"] if p["id"] != "K03"]
    assert not st.contract(s, "PaperA")["promises"][0]["met"]


def test_study_without_promises_gets_no_contract_check():
    s = study3()
    for p in s["papers"]:
        p["promises"] = []
    assert "contract" not in {i["kind"] for i in st.validate_study(s)}


def test_contribution_absent_is_a_blocking_review_kind():
    assert st.KINDS["contribution_absent"][0] is True


# ---------------------------------------------------------------- finalize, derived

def test_finalize_copies_plan_and_computes_baseline_differences():
    s = study3()
    assert [p["cites"] for p in s["papers"]] == [[], ["PaperA"], ["PaperB", "PaperA"]]
    assert s["links"] == plan3()["links"]
    assert s["derived"] == [{"id": "D1", "kind": "difference", "design": "X1", "measure": "N3", "context": None,
                             "inputs": ["V2", "V1"], "baseline": "V1", "value": 5.5}]


def test_derived_only_for_baselines_and_numbers():
    raw = raw3()
    raw["designs"][0]["baseline"] = None
    assert st.finalize(raw, plan3(), "c")["derived"] == []
    raw = raw3()
    raw["measurements"][1]["value"] = "high"
    assert st.finalize(raw, plan3(), "c")["derived"] == []
    raw = raw3()
    raw["derived"] = [{"id": "D9", "value": 99}]            # model-written derived is ignored
    assert st.finalize(raw, plan3(), "c")["derived"][0]["id"] == "D1"


def test_derived_groups_by_context():
    raw = raw3()
    raw["entities"].append({"id": "N4", "kind": "dataset", "name": "ds", "description": "d"})
    raw["measurements"] = [
        {"id": f"V{i}", "design": "X1", "subject": s, "context": "N4", "condition": "mean", "measure": "N3", "value": v}
        for i, (s, v) in enumerate([("N2", 1.0), ("N1", 3.0)], 1)] + [
        {"id": "V3", "design": "X1", "subject": "N2", "context": None, "condition": "mean", "measure": "N3", "value": 2.0},
        {"id": "V4", "design": "X1", "subject": "N1", "context": None, "condition": "mean", "measure": "N3", "value": 2.5}]
    d = st.finalize(raw, plan3(), "c")["derived"]
    assert [(x["context"], x["value"]) for x in d] == [("N4", 2.0), (None, 0.5)]


# ---------------------------------------------------------------- validate_study: rules 1-8

def test_good_study_is_valid_and_needs_no_hypothesis_limitation_or_measurement():
    assert st.validate_study(study3(), plan3()) == []
    s = st.finalize(taxonomy_raw(), taxonomy_plan(), "c")
    assert st.validate_study(s, taxonomy_plan()) == []


def mutate(edit):
    s = study3()
    edit(s)
    return st.validate_study(s, plan3())


@pytest.mark.parametrize("edit,kind", [
    (lambda s: s["propositions"][0].update(id="K1"), "schema"),                       # rule 1: id format
    (lambda s: s["propositions"][1].update(id="K01"), "schema"),                      # duplicate
    (lambda s: s["entities"][0].update(id="M1"), "schema"),
    (lambda s: s["propositions"][2].update(design="X9"), "schema"),                   # unresolved reference
    (lambda s: s["measurements"][0].update(subject="N9"), "schema"),
    (lambda s: s["propositions"][3]["relations"].append({"rel": "qualifies", "target": "K99"}), "schema"),
    (lambda s: s["propositions"][0].update(type="ResearchMotivation"), "vocab"),      # rule 2
    (lambda s: s["propositions"][0].update(status="tested"), "vocab"),
    (lambda s: s["propositions"][3]["relations"].append({"rel": "investigates", "target": "K01"}), "vocab"),
    (lambda s: s["propositions"][3]["relations"].append({"rel": "supports", "target": "K04"}), "schema"),   # self
    (lambda s: s["links"][0].update(kind="cites"), "link"),
    (lambda s: s["propositions"][6].update(fidelity="wrong"), "vocab"),
    (lambda s: s["measurements"][0].update(value=True), "schema"),                    # rule 3
    (lambda s: s["measurements"][0].update(design="X7"), "schema"),
    (lambda s: s["propositions"][6].update(attributes_to="PaperC"), "attribution"),   # rule 5
    (lambda s: s["propositions"][6].update(about="K05"), "attribution"),
    (lambda s: s["propositions"][6].update(about="K07"), "attribution"),
    (lambda s: s["propositions"][2].update(fidelity="accurate"), "attribution"),
    (lambda s: [s["propositions"].remove(p) for p in s["propositions"][:3]], "size"),  # rule 6
    (lambda s: s["propositions"].remove(s["propositions"][11]), "attribution"),       # rule 7
    (lambda s: s["derived"].clear(), "derived"),                                      # rule 4
    (lambda s: s["papers"][0].update(title="changed"), "plan"),                       # rule 8
    (lambda s: s["links"][1].update(kind="critiques"), "plan"),
])
def test_validate_study_rules(edit, kind):
    assert kind in {i["kind"] for i in mutate(edit)}, mutate(edit)
    assert all(i["blocking"] and i["source"] == "python" for i in mutate(edit))


def test_rule_8_allows_changed_contributions():
    s = study3()
    s["papers"][0]["contribution"] = "Restated as an action."
    assert st.validate_study(s, plan3()) == []


def test_rule_4_wrong_derived_value():
    s = study3()
    s["derived"][0]["value"] = 1.0
    assert [i["kind"] for i in st.validate_study(s)] == ["derived"]


def test_measurement_text_values_and_no_context_are_fine():
    s = study3()
    s["measurements"][1]["value"] = "category X"
    s["derived"] = st.compute_derived(s)
    assert st.validate_study(s, plan3()) == []


def test_baseline_without_baseline_row_is_reported():
    s = study3()
    s["measurements"].pop(0)
    s["derived"] = st.compute_derived(s)
    assert [(i["kind"], i["targets"]) for i in st.validate_study(s)] == [("derived", ["X1"])]


def test_non_dict_and_broken_tables_do_not_crash():
    assert st.validate_study("x")[0]["kind"] == "schema"
    s = study3()
    s["propositions"] = "nope"
    assert st.validate_study(s)[0]["kind"] == "schema"


# ---------------------------------------------------------------- issues

def test_issue_keys():
    a = st.make_issue("review", "wrong_relation", ["K03", "K01"], "d")
    assert a["key"] == "wrong_relation:K01,K03" and a["blocking"] and a["source"] == "review"
    assert st.issue_key(a) == a["key"]
    assert not st.make_issue("review", "missing_detail", ["K01"], "d")["blocking"]
    p = st.make_issue("python", "plan", [], "some detail")
    assert p["key"].startswith("python:") and len(p["key"]) == len("python:") + 10 and p["blocking"]
    assert st.make_issue("python", "plan", [], "some detail")["key"] == p["key"]
    assert st.make_issue("python", "size", ["PaperA"], "x")["key"] == "size:PaperA"


def test_merge_issues_one_per_key():
    a, b = st.make_issue("review", "wrong_relation", ["K01"], "one"), st.make_issue("review", "wrong_relation", ["K01"], "two")
    assert len(st.merge_issues([a, b])) == 1


# ---------------------------------------------------------------- apply_ops, dependents

def test_apply_ops_untouched_items_stay_identical_and_input_is_not_changed():
    s = study3()
    before = copy.deepcopy(s)
    fixed = {**pick(s, "K03"), "statement": "better"}
    new = st.apply_ops(s, [{"op": "upsert", "table": "propositions", "item": fixed}])
    assert s == before
    assert new["propositions"][2] == fixed
    assert [p for i, p in enumerate(new["propositions"]) if i != 2] == [p for i, p in enumerate(s["propositions"]) if i != 2]
    assert new["entities"] == s["entities"] and new["papers"] == s["papers"] and new["derived"] == s["derived"]


def test_apply_ops_add_and_set_contribution_and_derived_recomputed():
    s = study3()
    ops = [{"op": "upsert", "table": "propositions", "item": prop("K15", "PaperC")},
           {"op": "upsert", "table": "measurements", "item": {**s["measurements"][1], "value": 20.0}},
           {"op": "set_contribution", "paper": "PaperA", "text": "Does Z."}]
    new = st.apply_ops(s, ops)
    assert new["propositions"][-1]["id"] == "K15" and new["papers"][0]["contribution"] == "Does Z."
    assert new["derived"][0]["value"] == 6.0
    assert new["papers"][1] == s["papers"][1]


def test_remove_proposition_cascades():
    s = study3()
    new = st.apply_ops(s, [{"op": "remove", "table": "propositions", "id": "K03"}])
    ids = {p["id"] for p in new["propositions"]}
    assert "K03" not in ids and "K07" not in ids and "K12" not in ids         # claims about K03 are removed
    assert pick(new, "K04")["relations"] == []                                # relation to K03 dropped


def test_remove_other_tables_and_bad_ops():
    s = study3()
    assert len(st.apply_ops(s, [{"op": "remove", "table": "measurements", "id": "V2"}])["derived"]) == 0
    for bad in ([{"op": "remove", "table": "propositions", "id": "K99"}], [{"op": "dance"}], "x",
                [{"op": "upsert", "table": "papers", "item": {"id": "PaperA"}}],
                [{"op": "upsert", "table": "entities", "item": {"name": "no id"}}],
                [{"op": "set_contribution", "paper": "Nope", "text": "x"}]):
        with pytest.raises(ValueError):
            st.apply_ops(s, bad)


def test_dependents():
    s = study3()
    assert st.dependents(s, ["K03"]) == ["K02", "K04", "K07", "K12", "X1"]
    assert st.dependents(s, ["X1"]) == ["D1", "K02", "K03", "N1", "N2", "N3", "V1", "V2"]
    assert "K03" not in st.dependents(s, ["K03"])
    assert st.dependents(s, ["V1"]) == ["D1", "N2", "N3", "X1"]


# ---------------------------------------------------------------- review

def test_review_blocking_comes_from_the_kind_table(tmp_path):
    reply = {"issues": [{"kind": "wrong_relation", "targets": ["K04"], "detail": "d", "blocking": False},
                        {"kind": "unclear_statement", "targets": ["K01"], "detail": "d", "blocking": True}]}
    ask = Router(review=reply)
    out = st.review_study(cfg_for(tmp_path, ask), study3(), plan3())
    assert {i["kind"]: i["blocking"] for i in out} == {"wrong_relation": True, "unclear_statement": False}
    assert ask.calls == [("review", "low")]


def test_review_rejects_unknown_kinds_and_targets_then_repairs(tmp_path):
    replies = iter([review_reply(("invented", ["K01"], "d")), review_reply(("wrong_relation", ["K99"], "d")),
                    review_reply(("wrong_relation", ["K04"], "d"))])
    ask = Router(review=lambda p: next(replies))
    cfg = cfg_for(tmp_path, ask, retries=2)
    assert [i["key"] for i in st.review_study(cfg, study3(), plan3())] == ["wrong_relation:K04"]
    with pytest.raises(StageError):
        st.review_study(cfg_for(tmp_path, Router(review=review_reply(("x", [], ""))), retries=0), study3(), plan3())


def test_review_scope_limits_items_and_keeps_read_only_context(tmp_path):
    seen = []
    ask = Router(review=lambda p: seen.append(section(p, "ITEMS", "Status definitions")) or {"issues": []})
    st.review_study(cfg_for(tmp_path, ask), study3(), plan3(), scope_ids={"K07"})
    items = seen[0]
    assert [p["id"] for p in items["propositions"]] == ["K07"]
    ctx = {p["id"] for p in items["context_propositions"]}
    assert "K03" in ctx                                          # what K07 refers to, plus the rest of K07's paper
    assert {p["id"] for p in study3()["propositions"] if p["paper"] == "PaperB"} <= ctx | {"K07"}
    assert items["under_review"] == ["K07"]


def test_review_prompt_gets_plan_definitions_and_kinds(tmp_path):
    seen = []
    ask = Router(review=lambda p: seen.append(p) or {"issues": []})
    st.review_study(cfg_for(tmp_path, ask), study3(), plan3())
    p = seen[0]
    assert "Measures X." in p and "`status_unsupported` (blocking)" in p and "`missing_detail` (minor)" in p
    assert st.DEFS["statuses"]["established"] in p


# ---------------------------------------------------------------- build_study

def test_build_clean_run_saves_artifacts(tmp_path):
    ask = Router(knowledge=raw3(), review={"issues": []})
    cfg = cfg_for(tmp_path, ask)
    s = st.build_study(plan3(), {}, cfg)
    assert s == study3() and ask.n("repair") == 0 and ask.n("review") == 1
    assert ("knowledge", None) in ask.calls and ("review", "low") in ask.calls
    d = cfg.out / "private" / "study_repair"
    assert {p.name for p in d.iterdir()} >= {"v0.json", "issues.json", "best.json", "minor.json"}


def test_build_repairs_with_ops_then_does_a_final_full_review(tmp_path):
    raw = raw3()
    raw["propositions"][2]["statement"] = "BAD result"
    fix = {"ops": [{"op": "upsert", "table": "propositions", "item": {**pick(study3(), "K03"), "statement": "good"}}]}
    ask = Router(knowledge=raw, review=bad_reviewer, repair=fix)
    cfg = cfg_for(tmp_path, ask)
    s = st.build_study(plan3(), {}, cfg)
    assert pick(s, "K03")["statement"] == "good" and pick(s, "K04") == pick(study3(), "K04")
    assert ask.n("repair") == 1 and ask.n("review") == 3        # full, changed items + dependents, final full
    d = cfg.out / "private" / "study_repair"
    assert (d / "ops_1.json").exists() and (d / "v1.json").exists()
    ledger = __import__("json").loads((d / "issues.json").read_text())
    assert [h["state"] for h in ledger["conflict_unexplained:K03"]] == ["open", "resolved"]


def test_repair_prompt_has_study_issues_dependents_resolved_and_plan(tmp_path):
    raw = raw3()
    raw["propositions"][2]["statement"] = "BAD result"
    seen = []
    fix = {"ops": [{"op": "upsert", "table": "propositions", "item": {**pick(study3(), "K03"), "statement": "ok"}}]}
    ask = Router(knowledge=raw, review=bad_reviewer, repair=lambda p: seen.append(p) or fix)
    st.build_study(plan3(), {"citation_errors": 0}, cfg_for(tmp_path, ask))
    p = seen[0]
    assert section(p, "STUDY", "ISSUES")["id"] == "collection_001"
    assert section(p, "ISSUES", "DEPENDENTS")[0]["key"] == "conflict_unexplained:K03"
    assert "K07" in section(p, "DEPENDENTS", "RESOLVED")["K03"]
    assert section(p, "PLAN", "OPTIONS")["problem"] == "p"


def test_ops_that_resolve_nothing_are_rejected_and_the_old_version_is_kept(tmp_path):
    raw = raw3()
    raw["propositions"][2]["statement"] = "BAD result"
    noop = {"ops": [{"op": "upsert", "table": "propositions", "item": {**pick(study3(), "K01"), "statement": "x"}}]}
    ask = Router(knowledge=raw, review=bad_reviewer, repair=noop)
    cfg = cfg_for(tmp_path, ask, repair_rounds=2)
    with pytest.raises(StageError) as e:
        st.build_study(plan3(), {}, cfg)
    assert e.value.stage == "study" and ask.n("repair") == 2
    d = cfg.out / "private" / "study_repair"
    import json
    assert not json.loads((d / "v1.json").read_text())["accepted"]
    assert pick(json.loads((d / "best.json").read_text())["study"], "K01")["statement"] != "x"


def test_invalid_repair_reply_costs_a_round_and_is_recorded(tmp_path):
    raw = raw3()
    raw["propositions"][2]["statement"] = "BAD result"
    ask = Router(knowledge=raw, review=bad_reviewer, repair={"ops": [{"op": "dance"}]})
    with pytest.raises(StageError):
        st.build_study(plan3(), {}, cfg_for(tmp_path, ask, repair_rounds=1))
    assert ask.n("repair") == 2                      # first try plus one llm-level retry


def test_fallback_removes_the_optional_proposition(tmp_path):
    raw = raw3()
    raw["propositions"][4 - 1]["statement"] = "BAD limitation"          # K04, the optional limitation
    noop = {"ops": [{"op": "upsert", "table": "propositions", "item": {**pick(study3(), "K01"), "statement": "x"}}]}
    ask = Router(knowledge=raw, review=bad_reviewer, repair=noop)
    s = st.build_study(plan3(), {}, cfg_for(tmp_path, ask, repair_rounds=1))
    assert "K04" not in {p["id"] for p in s["propositions"]}
    assert st.validate_study(s, plan3()) == []


def test_fallback_cannot_break_python_rules(tmp_path):
    raw = raw3()
    raw["propositions"][6]["statement"] = "BAD claim"                    # K07 is PaperB's only claim about PaperA
    noop = {"ops": [{"op": "upsert", "table": "propositions", "item": {**pick(study3(), "K01"), "statement": "x"}}]}
    ask = Router(knowledge=raw, review=bad_reviewer, repair=noop)
    with pytest.raises(StageError, match="Python rule"):
        st.build_study(plan3(), {}, cfg_for(tmp_path, ask, repair_rounds=1))


def test_python_issues_go_to_repair_too(tmp_path):
    raw = raw3()
    raw["propositions"][0]["type"] = "ResearchMotivation"
    fix = {"ops": [{"op": "upsert", "table": "propositions", "item": prop("K01", "PaperA", "Motivation", "proposed")}]}
    ask = Router(knowledge=raw, review={"issues": []}, repair=fix)
    s = st.build_study(plan3(), {}, cfg_for(tmp_path, ask))
    assert pick(s, "K01")["type"] == "Motivation"


def test_minor_issues_never_block_and_are_saved(tmp_path):
    ask = Router(knowledge=raw3(), review=review_reply(("unclear_statement", ["K01"], "vague")))
    cfg = cfg_for(tmp_path, ask)
    st.build_study(plan3(), {}, cfg)
    assert ask.n("repair") == 0
    import json
    assert json.loads((cfg.out / "private" / "study_repair" / "minor.json").read_text())[0]["kind"] == "unclear_statement"


def test_generation_shape_check_triggers_llm_retry(tmp_path):
    replies = iter([{"propositions": "nope"}, raw3()])
    ask = Router(knowledge=lambda p: next(replies), review={"issues": []})
    assert st.build_study(plan3(), {}, cfg_for(tmp_path, ask)) == study3()


# ---------------------------------------------------------------- export

def test_to_ttl_is_deterministic_and_parses_back():
    s = study3()
    a, b = st.to_ttl(s), st.to_ttl(copy.deepcopy(s))
    assert a == b
    g = Graph().parse(data=a, format="turtle")
    n = lambda cls: len(list(g.subjects(RDF.type, st.SCI[cls])))  # noqa: E731
    assert (n("Paper"), n("PaperLink"), n("Entity"), n("Design"), n("Measurement"), n("Derived")) == (3, 3, 3, 1, 2, 1)
    assert n("Observation") == 3 and n("AttributedClaim") == 3 and n("Limitation") == 1
    assert (st.SCI.status in set(g.predicates())) and len(g) > 150
    assert len(g) == len(Graph().parse(data=st.to_ttl(study3()), format="turtle"))


def test_to_ttl_conceptual_study_with_text_values():
    s = st.finalize(taxonomy_raw(), taxonomy_plan(), "c")
    g = Graph().parse(data=st.to_ttl(s), format="turtle")
    assert not list(g.subjects(RDF.type, st.SCI.Design)) and len(list(g.subjects(RDF.type, st.SCI.Paper))) == 2


# ---------------------------------------------------------------- prompts

PROMPTS = ["plan_study", "generate_knowledge", "review_study", "repair_study"]


def filled(name):
    text, _ = llm.prompt(name)
    return llm.fill(text, **st.vocab_values())


def test_status_definitions_identical_in_three_prompts():
    block = "\n".join(f"- `{k}`: {v}" for k, v in st.DEFS["statuses"].items())
    for n in ("generate_knowledge", "review_study", "repair_study"):
        assert "{{statuses}}" in llm.prompt(n)[0] and block in filled(n)
    assert st.DEFS["statuses"]["proposed"] == "Put forward by the paper (a definition, framework, method or category scheme); nothing to test."


@pytest.mark.parametrize("name,groups", [("plan_study", ["link_kinds"]),
                                         ("generate_knowledge", ["types", "statuses", "relations", "fidelities"]),
                                         ("review_study", ["statuses"]),
                                         ("repair_study", ["types", "statuses", "relations", "fidelities"])])
def test_prompts_list_exactly_the_ontology_values(name, groups):
    import re
    text = filled(name)
    assert not [m for m in re.findall(r"\{\{(\w+)\}\}", text) if m in st.DEFS or m == "kinds"]
    for g in groups:
        block = st.vocab_values()[g]
        assert block in text
        assert re.findall(r"^- `(\w+)`", block, re.M) == list(st.DEFS[g])
    # a vocabulary group a prompt does not use must not be listed by hand
    for g in set(st.DEFS) - set(groups):
        assert st.vocab_values()[g] not in text


def test_review_prompt_lists_the_kinds_table_exactly():
    text = filled("review_study")
    for kind, (blocking, meaning) in st.KINDS.items():
        assert f"- `{kind}` ({'blocking' if blocking else 'minor'}): {meaning}" in text


def test_prompts_require_no_scientific_shape():
    for n in PROMPTS:
        t = llm.prompt(n)[0].lower()
        for phrase in ("must have hypotheses", "at least two hypotheses", "need a limitation", "exactly one overstated",
                       "must include experiments", "must report numbers"):
            assert phrase not in t
    k = llm.prompt("generate_knowledge")[0]
    assert "A paper without a measured promise needs no measurements" in k and "ONLY source of intentional non-accurate" in k
    assert "does not say what it proves" in llm.prompt("plan_study")[0] or "what the paper DOES" in llm.prompt("plan_study")[0]
    assert "not conflicts" in llm.prompt("review_study")[0].lower() or "NOT conflicts" in llm.prompt("review_study")[0]


def test_prompt_examples_avoid_information_retrieval():
    for n in PROMPTS:
        t = llm.prompt(n)[0].lower()
        for w in ("retriev", "ndcg", "dense", "legal"):
            assert w not in t


def test_v1_prompts_are_never_loaded():
    assert "plan_study" in llm.prompt_versions() and not any(k.startswith("v1") for k in llm.prompt_versions())
