import copy
import json

import pytest
from rdflib import RDF, Graph

from paperfactory.kgbench import llm, study as st
from paperfactory.kgbench.llm import Config, StageError

from .study_fixtures import Router, pick, prop, raw3, review_reply, section, study3, taxonomy_raw


def cfg_for(tmp_path, ask, **kw):
    return Config(out=tmp_path / "collection_001", ask=ask, n_papers=3, **{"retries": 1, **kw})


# ---------------------------------------------------------------- vocabulary

def test_vocabulary_comes_from_the_ontology():
    assert set(st.TYPES) >= {"Definition", "Distinction", "Contribution", "Limitation", "AttributedClaim"}
    assert len(st.TYPES) == 16 and "ResearchMotivation" not in st.TYPES and "Proposition" not in st.TYPES
    assert {"Example", "Implication"} <= set(st.TYPES)                       # ontology version 3
    assert st.STATUS == ["established", "proposed", "hypothesised", "inferred", "open", "refuted", "inconclusive"]
    assert "competesWith" in st.RELS and "investigates" not in st.RELS and len(st.RELS) == 12
    assert st.LINK_KINDS == ["extends", "refines", "replicates", "applies", "compares", "validates", "develops",
                             "synthesises", "disputes", "critiques"]
    assert st.FIDELITY == ["accurate", "overstated", "inaccurate"]


def test_no_v1_shape_names_left():
    for name in ("PAPER_KINDS", "REL_KINDS", "ENTITY_KINDS", "PROPS_PER_PAPER", "from_ttl", "project"):
        assert not hasattr(st, name)


# ---------------------------------------------------------------- finalize, validate

def test_finalize_adds_promised_ids_cites_and_baseline_differences():
    s = study3()
    assert [p["cites"] for p in s["papers"]] == [[], ["PaperA"], ["PaperB", "PaperA"]]
    assert s["papers"][0]["promised"] == [{"id": "PaperA.C1", "what": "yield with and without X", "delivered_by": ["X1", "K03"]}]
    assert s["derived"] == [{"id": "D1", "kind": "difference", "design": "X1", "measure": "N3", "context": None,
                             "inputs": ["V2", "V1"], "baseline": "V1", "value": 5.5}]


def test_good_worlds_are_valid_with_any_shape():
    assert st.validate_study(study3(), 3) == []
    assert st.validate_study(st.finalize(taxonomy_raw(), "c"), 2) == []        # no design, measurement, limitation


def mutate(edit, n=3):
    s = study3()
    edit(s)
    return st.validate_study(s, n)


@pytest.mark.parametrize("edit,kind", [
    (lambda s: s["propositions"][0].update(id="K1"), "schema"),
    (lambda s: s["propositions"][1].update(id="K01"), "schema"),
    (lambda s: s["propositions"][2].update(design="X9"), "schema"),
    (lambda s: s["measurements"][0].update(subject="N9"), "schema"),
    (lambda s: s["propositions"][3]["relations"].append({"rel": "qualifies", "target": "K99"}), "schema"),
    (lambda s: s["propositions"][0].update(type="ResearchMotivation"), "vocab"),
    (lambda s: s["propositions"][0].update(status="tested"), "vocab"),
    (lambda s: s["links"][0].update(kind="cites"), "link"),
    (lambda s: s["propositions"][6].update(attributes_to="PaperC"), "attribution"),
    (lambda s: s["propositions"][6].update(about="K07"), "attribution"),
    (lambda s: s["propositions"].remove(s["propositions"][11]), "attribution"),
    (lambda s: s["derived"].clear(), "derived"),
    (lambda s: s["papers"][0].update(title="Working title: x"), "schema"),
    (lambda s: s["papers"].reverse(), "schema"),                                       # oldest first
    (lambda s: s["papers"][1].update(contribution=s["papers"][0]["contribution"]), "schema"),
    (lambda s: s["papers"][0]["promised"][0].update(delivered_by=["K05"]), "promised"),   # not of this paper
    (lambda s: s["papers"][0]["promised"][0].update(delivered_by=[]), "promised"),
    (lambda s: s["papers"][0].update(promised=[]), "promised"),
    (lambda s: s["papers"][0].update(promised=[{"id": "PaperA.C2", "what": "x", "delivered_by": ["K03"]}]), "promised"),
])
def test_validate_study_rules(edit, kind):
    issues = mutate(edit)
    assert kind in {i["kind"] for i in issues}, issues
    assert all(i["source"] == "python" for i in issues)


def test_collection_size_and_no_fixed_proposition_minimum():
    assert "schema" in {i["kind"] for i in mutate(lambda s: None, n=4)}
    s = study3()
    s["propositions"] = [p for p in s["propositions"] if p["paper"] != "PaperA" or p["id"] in ("K03", "K02")]
    s["propositions"] = [p for p in s["propositions"] if p["id"] != "K12" and p["about"] not in ("K01", "K04", "K13")]
    assert "size" not in {i["kind"] for i in st.validate_study(s, 3)}              # 2 propositions are fine


def test_study_without_promised_key_is_not_checked_for_it():
    s = study3()
    for p in s["papers"]:
        del p["promised"]
    assert st.validate_study(s, 3) == []


def test_ids_inside_text_are_a_leak():
    assert "leak" in {i["kind"] for i in mutate(lambda s: s["entities"][0].update(name="the PaperA treatment"))}


def test_rule_4_wrong_derived_value():
    s = study3()
    s["derived"][0]["value"] = 1.0
    assert [i["kind"] for i in st.validate_study(s)] == ["derived"]


def test_non_dict_and_broken_tables_do_not_crash():
    assert st.validate_study("x")[0]["kind"] == "schema"
    s = study3()
    s["propositions"] = "nope"
    assert st.validate_study(s)[0]["kind"] == "schema"


def test_malformed_raw_world_is_reported_not_raised():
    for raw in ({}, {"papers": [1]}, {"papers": "x"}, {"papers": [{"id": "PaperA", "promised": "x"}]}):
        assert st._check_world(raw, 3, "c")


def test_the_pilot_a_keyerror_shape_is_tolerated():
    """A recorded repair wrote relations as {"kind", "to"}; apply_ops now reads them as {"rel", "target"}."""
    s = study3()
    item = {**pick(s, "K04"), "relations": [{"kind": "qualifies", "to": "K03"}]}
    new = st.apply_ops(s, [{"op": "upsert", "table": "propositions", "item": item}])
    assert pick(new, "K04")["relations"] == [{"rel": "qualifies", "target": "K03"}]
    assert st.validate_study(new, 3) == []


def test_set_promised_renumbers_and_is_checked():
    s = study3()
    new = st.apply_ops(s, [{"op": "set_promised", "paper": "PaperA", "promised": [
        {"what": "a", "delivered_by": ["K03"]}, {"what": "b", "delivered_by": ["X1"]}]}])
    assert [x["id"] for x in new["papers"][0]["promised"]] == ["PaperA.C1", "PaperA.C2"]
    assert st.validate_study(new, 3) == []
    with pytest.raises(ValueError):
        st.apply_ops(s, [{"op": "set_promised", "paper": "PaperA", "promised": []}])


def test_derived_only_for_baselines_and_numbers():
    raw = raw3()
    raw["designs"][0]["baseline"] = None
    assert st.finalize(raw, "c")["derived"] == []
    raw = raw3()
    raw["measurements"][1]["value"] = "high"
    assert st.finalize(raw, "c")["derived"] == []
    raw = raw3()
    raw["derived"] = [{"id": "D9", "value": 99}]            # model-written derived is ignored
    assert st.finalize(raw, "c")["derived"][0]["id"] == "D1"


def test_derived_groups_by_context():
    raw = raw3()
    raw["entities"].append({"id": "N4", "kind": "dataset", "name": "ds", "description": "d"})
    raw["measurements"] = [
        {"id": f"V{i}", "design": "X1", "subject": s, "context": "N4", "condition": "mean", "measure": "N3", "value": v}
        for i, (s, v) in enumerate([("N2", 1.0), ("N1", 3.0)], 1)] + [
        {"id": "V3", "design": "X1", "subject": "N2", "context": None, "condition": "mean", "measure": "N3", "value": 2.0},
        {"id": "V4", "design": "X1", "subject": "N1", "context": None, "condition": "mean", "measure": "N3", "value": 2.5}]
    d = st.finalize(raw, "c")["derived"]
    assert [(x["context"], x["value"]) for x in d] == [("N4", 2.0), (None, 0.5)]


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



# ---------------------------------------------------------------- the world stage

def good_world(tmp_path, ask, **kw):
    return st.build_world({"text": "idea", "options": {}}, cfg_for(tmp_path, ask, **kw))


def test_clean_world_is_one_generate_and_one_review_call(tmp_path):
    ask = Router(world=raw3(), review={"issues": []})
    assert good_world(tmp_path, ask) == study3()
    assert ask.calls == [("world", None), ("review", "low")]
    rec = json.loads((tmp_path / "collection_001" / "private" / "world_review.json").read_text())
    assert rec == {"issues": [], "ops": [], "unresolved": []}


def test_generation_shape_and_python_checks_trigger_a_retry(tmp_path):
    bad = raw3()
    bad["papers"][0]["promised"][0]["delivered_by"] = ["K99"]
    replies = iter([{"propositions": "nope"}, bad, raw3()])
    ask = Router(world=lambda p: next(replies), review={"issues": []})
    assert good_world(tmp_path, ask, retries=2) == study3()
    assert ask.n("world") == 3


def test_world_prompt_gets_vocabulary_and_no_counts():
    text = llm.fill(llm.prompt("generate_world")[0], idea="IDEA", options={}, n_papers="3", **st.vocab_values())
    assert "IDEA" in text and "Task: invent the world" in text and "{{" not in text
    for k in ("types", "statuses", "relations", "fidelities", "link_kinds"):
        assert st.vocab_values()[k] in text


def test_review_issues_get_one_repair_and_are_recorded_as_resolved(tmp_path):
    fixed = {**pick(study3(), "K03"), "statement": "better"}
    ops = {"ops": [{"op": "upsert", "table": "propositions", "item": fixed}]}
    seen = {}
    ask = Router(world=raw3(), review=review_reply(("status_unsupported", ["K03"], "d1"), ("measurement_mismatch", ["K03", "V2"], "d2")),
                 repair=lambda p: seen.setdefault("p", p) and ops)
    out = good_world(tmp_path, ask)
    assert pick(out, "K03")["statement"] == "better"
    assert ask.calls == [("world", None), ("review", "low"), ("repair", None)]       # one review, one repair, no re-review
    rec = json.loads((tmp_path / "collection_001" / "private" / "world_review.json").read_text())
    assert [(i["id"], i["resolved"]) for i in rec["issues"]] == [("i1", True), ("i2", True)]
    assert rec["unresolved"] == [] and rec["ops"] == ops["ops"]
    issues = section(seen["p"], "ISSUES", "DEPENDENTS")
    assert [i["id"] for i in issues] == ["i1", "i2"]                                    # ALL issues in one call


def test_an_issue_the_repair_left_open_stops_the_run_with_a_record(tmp_path):
    ops = {"ops": [{"op": "upsert", "table": "propositions", "item": {**pick(study3(), "K01"), "statement": "other"}}]}
    ask = Router(world=raw3(), review=review_reply(("conflict_unexplained", ["K03", "K13"], "d")), repair=ops)
    with pytest.raises(StageError, match="left open") as e:
        good_world(tmp_path, ask)
    assert e.value.details["unresolved"][0]["kind"] == "conflict_unexplained"
    rec = json.loads((tmp_path / "collection_001" / "private" / "world_review.json").read_text())
    assert rec["unresolved"] == ["i1"] and rec["issues"][0]["resolved"] is False
    assert ask.n("review") == 1                                                        # no second reviewer


def test_a_repair_that_breaks_a_python_rule_is_retried_then_fails(tmp_path):
    ops = {"ops": [{"op": "remove", "table": "propositions", "id": "K03"}]}              # K03 delivers PaperA.C1
    ask = Router(world=raw3(), review=review_reply(("status_unsupported", ["K03"], "d")), repair=ops)
    with pytest.raises(StageError):
        good_world(tmp_path, ask, retries=1)
    assert ask.n("repair") == 2
    assert json.loads((tmp_path / "collection_001" / "private" / "world_review.json").read_text())["repair_failed"]


def test_review_rejects_unknown_kinds_and_targets_then_repairs(tmp_path):
    replies = iter([review_reply(("contribution_absent", ["K01"], "d")), review_reply(("status_unsupported", ["K99"], "d")),
                    review_reply()])
    ask = Router(review=lambda p: next(replies))
    assert st.review_world(cfg_for(tmp_path, ask, retries=2), study3()) == [] and ask.n("review") == 3


def test_changed_ids_sees_promised_and_removed_items():
    s = study3()
    new = st.apply_ops(s, [{"op": "set_promised", "paper": "PaperB", "promised": [{"what": "x", "delivered_by": ["K08"]}]},
                           {"op": "remove", "table": "measurements", "id": "V2"}])
    assert st.changed_ids(s, new) == ["D1", "PaperB", "PaperB.C1", "V2"]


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
    s = st.finalize(taxonomy_raw(), "c")
    g = Graph().parse(data=st.to_ttl(s), format="turtle")
    assert not list(g.subjects(RDF.type, st.SCI.Design)) and len(list(g.subjects(RDF.type, st.SCI.Paper))) == 2


# ---------------------------------------------------------------- prompts

PROMPTS = ["generate_world", "review_world", "repair_world"]


def filled(name):
    text, _ = llm.prompt(name)
    return llm.fill(text, **st.vocab_values())


def test_status_definitions_identical_in_the_world_prompts():
    block = "\n".join(f"- `{k}`: {v}" for k, v in st.DEFS["statuses"].items())
    for n in PROMPTS:
        assert "{{statuses}}" in llm.prompt(n)[0] and block in filled(n)


@pytest.mark.parametrize("name,groups", [("generate_world", ["types", "statuses", "relations", "fidelities", "link_kinds"]),
                                         ("review_world", ["statuses", "kinds"]),
                                         ("repair_world", ["types", "statuses", "relations", "fidelities"])])
def test_prompts_list_exactly_the_ontology_values(name, groups):
    import re
    text = filled(name)
    assert not [m for m in re.findall(r"\{\{(\w+)\}\}", text) if m in st.DEFS or m == "kinds"]
    for g in groups:
        block = st.vocab_values()[g]
        assert block in text
        assert re.findall(r"^- `(\w+)`", block, re.M) == list((st.DEFS | {"kinds": st.KINDS})[g])


def test_review_kinds_are_the_five_material_kinds():
    assert list(st.KINDS) == ["conflict_unexplained", "status_unsupported", "measurement_mismatch",
                              "attribution_mismatch", "promise_undelivered"]


def test_prompts_force_no_counts_and_no_research_shape():
    t = llm.prompt("generate_world")[0]
    for phrase in ("must have hypotheses", "at least two hypotheses", "need a limitation", "must include experiments",
                   "4 to 20", "8 to 14", "promise kinds", "exactly one overstated"):
        assert phrase not in t
    assert "Nothing forces experiments" in t and "ONLY source of intentional non-accurate" in t
    assert "NOT issues" in llm.prompt("review_world")[0]


def test_prompt_examples_avoid_the_development_domains():
    for n in PROMPTS + ["check_paper_integrity"]:
        t = llm.prompt(n)[0].lower()
        for w in ("retriev", "ndcg", "dense", "legal", "taxonom"):
            assert w not in t


def test_only_live_prompts_are_loaded():
    names = set(llm.prompt_versions())
    assert {"generate_world", "review_world", "repair_world", "check_paper_integrity"} <= names
    assert not names & {"plan_study", "add_promises", "verify_paper", "check_support", "classify_claims", "generate_questions",
                        "generate_gold", "blind_answer_retry"}


def test_recorded_legal_paperb_derived_values_use_the_same_condition_baseline():
    """Recorded world of simplified_legal_001: PaperB's design has one baseline subject but rows of two conditions.
    Each difference is against the baseline subject's row of the SAME condition (was -0.090, must be -0.030)."""
    from pathlib import Path
    from paperfactory.kgbench.papers import render_tables
    s = json.loads((Path(__file__).parent / "fixtures" / "simplified_legal_001_world.json").read_text())
    row = {m["id"]: m for m in s["measurements"]}
    base_subject = {d["id"]: d["baseline"]["subject"] for d in s["designs"] if d["baseline"]}
    derived = st.compute_derived(s)
    assert derived and any(d["design"] == "X2" for d in derived)
    for d in derived:
        r, b = row[d["inputs"][0]], row[d["inputs"][1]]
        assert b["subject"] == base_subject[d["design"]] and b["condition"] == r["condition"]
        assert (b["design"], b["measure"], b["context"]) == (r["design"], r["measure"], r["context"])
        assert d["value"] == pytest.approx(r["value"] - b["value"])
    x2 = {d["inputs"][0]: d["value"] for d in derived if d["design"] == "X2"}
    assert x2 == {"V4": pytest.approx(-0.25), "V6": pytest.approx(-0.03)}      # baseline rows themselves get none
    s["derived"] = derived
    assert "-0.090" not in render_tables(s, "PaperB")[0]["markdown"]
    assert st.validate_study(s) == [] or all(i["kind"] != "derived" for i in st.validate_study(s))


def test_no_matching_baseline_row_leaves_the_difference_empty():
    s = json.loads((__import__("pathlib").Path(__file__).parent / "fixtures" / "simplified_legal_001_world.json").read_text())
    s["measurements"] = [m for m in s["measurements"] if m["id"] != "V7"]       # no baseline row for the 2nd condition
    assert [d["inputs"][0] for d in st.compute_derived(s) if d["design"] == "X2"] == ["V4"]


# ---------------------------------------------------------------- richer world: tables, units, sizes, pooled values

def rich3() -> dict:
    """study3 plus a descriptive table, a unit and sizes; PaperA's baseline value is re-measured on two parts."""
    raw = raw3()
    raw["entities"][2]["unit"] = "t/ha"
    raw["measurements"][0] |= {"n": 30}
    raw["measurements"] += [
        {"id": "V3", "design": "X1", "subject": "N2", "context": None, "condition": "north half", "measure": "N3", "value": 13.0, "n": 20},
        {"id": "V4", "design": "X1", "subject": "N2", "context": None, "condition": "south half", "measure": "N3", "value": 16.0, "n": 10}]
    raw["measurements"][0]["pools"] = ["V3", "V4"]                      # (20 x 13 + 10 x 16) / 30 = 14.0
    raw["tables"] = [{"id": "S1", "paper": "PaperA", "design": "X1", "kind": "protocol", "caption": "Field protocol.",
                      "columns": ["Step", "Setting"], "rows": [["Plot size", "4 m x 4 m"], ["Plots", 30]]}]
    return raw


def test_rich_world_is_valid_and_finalize_fills_the_new_optional_keys():
    s = st.finalize(rich3(), "c")
    assert st.validate_study(s, 3) == []
    assert s["entities"][0]["unit"] is None and s["entities"][2]["unit"] == "t/ha"
    assert s["measurements"][1]["n"] is None and s["measurements"][1]["pools"] == [] and s["tables"][0]["design"] == "X1"
    assert "S1" in st.all_ids(s)
    old = study3()
    del old["tables"]                                                   # a study stored before tables existed
    assert st.validate_study(old, 3) == [] and st.items(old, "tables") == []
    g = st.to_ttl(s)
    assert "DescriptiveTable" in g and "sci:pools st:V3" in g and st.to_ttl(s) == g


def test_pooled_value_must_equal_the_weighted_mean_of_its_parts():
    """Regression (simplified_legal_002): one paper reported 0.42 on 74 items, a later paper 0.44 and 0.31 on the 55
    and 19 items that make up the same 74. These cannot both hold: the parts pool to 0.40."""
    raw = rich3()
    raw["measurements"][0] |= {"value": 0.42, "n": 74}
    raw["measurements"][2] |= {"value": 0.44, "n": 55}
    raw["measurements"][3] |= {"value": 0.31, "n": 19}
    msg = [i["detail"] for i in st.validate_study(st.finalize(raw, "c"), 3) if i["kind"] == "pooled"]
    assert len(msg) == 1 and "V1 = 0.42" in msg[0] and "55 x 0.44 + 19 x 0.31" in msg[0] and "0.4066" in msg[0]
    raw["measurements"][0]["value"] = 0.41                              # 0.4066 rounds to 0.41: consistent
    assert [i for i in st.validate_study(st.finalize(raw, "c"), 3) if i["kind"] == "pooled"] == []
    raw["measurements"][0]["n"] = 80                                    # the sizes must add up as well
    assert any("n = 80" in i["detail"] for i in st.validate_study(st.finalize(raw, "c"), 3))
    raw["measurements"][0]["n"] = 74
    raw["measurements"][2]["n"] = None                                  # a part without its size cannot be checked
    assert any("needs `n`" in i["detail"] for i in st.validate_study(st.finalize(raw, "c"), 3))


def test_a_restated_value_pools_one_measurement_and_must_be_equal():
    raw = rich3()
    raw["measurements"].append({"id": "V5", "design": "X1", "subject": "N1", "context": None, "condition": "restated",
                                "measure": "N3", "value": 19.5, "pools": ["V2"]})
    assert [i for i in st.validate_study(st.finalize(raw, "c"), 3) if i["kind"] == "pooled"] == []
    raw["measurements"][-1]["value"] = 19.4
    assert any(i["kind"] == "pooled" and "V5 = 19.4" in i["detail"] for i in st.validate_study(st.finalize(raw, "c"), 3))
    raw["measurements"][-1]["pools"] = ["V9"]
    assert any("pools must list ids" in i["detail"] for i in st.validate_study(st.finalize(raw, "c"), 3))


@pytest.mark.parametrize("edit,needle", [
    (lambda t: t.update(rows=[["only", "one"]]), "rows must be 2 to"),
    (lambda t: t.update(rows=[["a", "b"], ["c"]]), "one non-empty cell"),
    (lambda t: t.update(rows=[["a", ""], ["c", "d"]]), "one non-empty cell"),
    (lambda t: t.update(columns=["only"]), "columns must be 2 to"),
    (lambda t: t.update(caption=""), "caption must be a non-empty string"),
    (lambda t: t.update(paper="PaperZ"), "unknown paper"),
    (lambda t: t.update(paper="PaperB"), "design of the same paper"),
    (lambda t: t.update(rows=[["see K03", "x"], ["c", "d"]]), "internal ids"),
    (lambda t: t.update(id="T1"), "does not match"),
])
def test_descriptive_table_rules(edit, needle):
    raw = rich3()
    edit(raw["tables"][0])
    assert any(needle in i["detail"] for i in st.validate_study(st.finalize(raw, "c"), 3))


def test_unit_and_n_shapes_and_table_ops():
    raw = rich3()
    raw["entities"][2]["unit"] = 5
    raw["measurements"][1]["n"] = 0
    d = " | ".join(i["detail"] for i in st.validate_study(st.finalize(raw, "c"), 3))
    assert "unit must be null or a short string" in d and "n must be null or a positive number" in d
    s = st.finalize(rich3(), "c")
    new = st.apply_ops(s, [{"op": "upsert", "table": "tables", "item": {**s["tables"][0], "caption": "New caption."}},
                           {"op": "upsert", "table": "tables", "item": {"id": "S2", "paper": "PaperB", "kind": "cases",
                                                                       "caption": "c", "columns": ["a", "b"], "rows": [[1, 2], [3, 4]]}}])
    assert st.changed_ids(s, new) == ["S1", "S2"] and new["tables"][1]["design"] is None and st.validate_study(new, 3) == []
    assert st.apply_ops(new, [{"op": "remove", "table": "tables", "id": "S2"}])["tables"] == new["tables"][:1]
