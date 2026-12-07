"""IR world, table builder, outline and plan check on the toy input (no model)."""
from __future__ import annotations

import copy

import pytest

from paperfactory import formats, ir, outline, run, tables

INP = run.load(run.TOY)
W = INP["world"]


def test_toy_input_passes_every_input_check() -> None:
    assert run.check_input(INP) == []
    for t in INP["tables"].values():
        assert formats.validate(t, "table") == []
    for s in INP["settings"].values():
        assert formats.validate(s, "settings") == []


def test_result_needs_dataset_and_one_value_per_setting() -> None:
    w = copy.deepcopy(W)
    r3 = next(f for f in w["facts"] if f["id"] == "R3")
    dup = dict(r3, id="R99", value=0.701)
    w["facts"].append(dup)
    assert any("R99" in e and "same (about, dataset, measure, setting)" in e for e in ir.check_world(w))
    dup["setting"] = {"depth": 1000}
    assert ir.check_world(w) == []                     # a named setting difference is another study
    del r3["dataset"]
    assert any("R3: a result needs `dataset`" in e for e in ir.check_world(w))


def test_conflict_question_allows_two_values() -> None:
    w = copy.deepcopy(W)
    r3 = next(f for f in w["facts"] if f["id"] == "R3")
    w["facts"].append(dict(r3, id="R99", value=0.701))
    w["questions"].append({"id": "q1", "text": "t", "about": {}, "answer": {"op": "conflict"},
                           "evidence_level": False, "overclaiming_papers": 0, "papers": ["P1"],
                           "facts": ["R3", "R99"]})
    assert ir.check_world(w) == []


def test_world_values_never_equal_real_values() -> None:
    assert ir.check_world(W, [0.712]) and "real published value" in ir.check_world(W, [0.712])[0]
    assert ir.check_world(W, [0.7124])                  # the same at the printed precision (0.712)
    assert ir.check_world(W, [0.7135]) == []


def test_collection_fact_and_absence() -> None:
    w = copy.deepcopy(W)
    f6 = next(f for f in w["facts"] if f["id"] == "F6")
    del f6["setting"]
    assert any("label_share needs setting.label" in e for e in ir.check_world(w))
    w = copy.deepcopy(W)
    w["facts"].append({"id": "A1", "kind": "absence", "role": "not_reported", "questions": [],
                       "about": {"method": "DepthGate"}, "dataset": "DL19", "measure": "ndcg10"})
    assert any("A1: says not reported" in e for e in ir.check_world(w))


def test_slots_and_statements() -> None:
    s = ir.slots(W)
    assert s["R3"] == "0.712" and s["R3.sd"] == "0.006" and "R1.sd" not in s
    assert s["F1"] == "1,204,388" and s["F5"] == "0.61"
    st = ir.statement(ir.facts_by_id(W)["R3"], W, runs=5)
    assert st == "DepthGate reaches nDCG@10 = {R3} (± {R3.sd} over 5 runs) on TREC DL 2019 (depth 100)"


def test_table_views() -> None:
    t1 = INP["tables"]["T1"]
    final = tables.render(t1, W, 1)
    writer = tables.render(t1, W, 1, view="writer")
    assert "| DepthGate (ours) | **0.712 ± 0.006†** | **0.534 ± 0.009** |" in final
    assert "| DepthGate (ours) | **{R3} ± {R3.sd}†** | **{R4} ± {R4.sd}** |" in writer
    assert final.startswith("**Table 1.** Effectiveness") and "|:---|---:|---:|" in final
    for line in writer.split("\n")[4:]:                 # body rows: no printed result number in the writer's view
        assert "0." not in line


def test_table_check_catches_free_numbers_and_foreign_facts() -> None:
    t = copy.deepcopy(INP["tables"]["T1"])
    t["rows"][1][2] = {"text": "0.655"}
    assert any("holds the number 0.655" in e for e in tables.check(t, W, INP["settings"]["P1"]))
    t = copy.deepcopy(INP["tables"]["T1"])
    t["rows"][0][2] = {"fact": "R7", "field": "value"}          # a P2 result in a P1 table
    assert any("R7 belongs to paper P2" in e for e in tables.check(t, W))
    t = copy.deepcopy(INP["tables"]["T1"])
    t["rows"][0][0] = {"text": "BM25 (depth 100)"}               # a settings-sheet value is a fine label
    assert tables.check(t, W, INP["settings"]["P1"]) == []


def test_outline_from_form_card() -> None:
    card = INP["forms"]["toy-method-1"]
    secs = outline.sections(card, 4)
    assert [s["kind"] for s in secs] == ["abstract", "intro", "related", "method", "setup", "results", "conclusion"]
    assert secs[3]["words"] > secs[1]["words"] > secs[6]["words"]
    assert sum(s["words"] for s in secs[1:]) == pytest.approx(4 * outline.WORDS_PER_PAGE - outline.ABSTRACT_WORDS, abs=5)


def test_plan_check_rejects_a_wrong_order_and_a_foreign_fact() -> None:
    plan = copy.deepcopy(INP["plans"]["P1"])
    args = (W, INP["forms"]["toy-method-1"], INP["tables"], INP["settings"]["P1"], INP["pool"])
    assert outline.check(plan, *args) == []
    plan["sections"][1], plan["sections"][2] = plan["sections"][2], plan["sections"][1]
    assert any("do not follow the card's order" in e for e in outline.check(plan, *args))
    plan = copy.deepcopy(INP["plans"]["P1"])
    plan["sections"][0]["paragraphs"][0]["placements"].append(
        {"fact": "F1", "form": "sentence", "level": "explicit", "questions": []})
    assert any("F1 belongs to P2" in e for e in outline.check(plan, *args))
    plan = copy.deepcopy(INP["plans"]["P1"])
    plan["brief"] += " It is faster by 37 percent."
    assert any("brief holds a number" in e for e in outline.check(plan, *args))
