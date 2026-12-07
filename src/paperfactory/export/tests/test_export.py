"""Export: the fixture exports; gold is recomputed by code and checked; bad inputs stop the export."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from paperfactory.export import ExportError, export, load_inputs
from paperfactory.export.gold import answer_for
from paperfactory.export.tests import fixture


def _rows(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


@pytest.fixture()
def inputs(tmp_path: Path):
    return load_inputs(*(lambda d: (d / "world.json", d / "papers", d / "questions.jsonl"))(
        fixture.write(tmp_path / "in")))


def test_fixture_exports_with_contract_shapes(inputs, tmp_path: Path) -> None:
    world, papers, questions, _ = inputs
    rep = export(world, papers, questions, tmp_path / "seed", tmp_path / "dataset")
    assert rep["counts"]["by_split"] == {"practice": 1, "locked": 2} and rep["writers"] == ["claude-haiku-5-5"]
    qs = _rows(tmp_path / "dataset" / "questions.jsonl")
    assert [set(q) for q in qs] == [{"id", "split", "type", "question", "papers", "facts"}] * 3   # spec stays out
    gold = {g["id"]: g for g in _rows(tmp_path / "dataset" / "gold.jsonl")}
    assert gold["Q1"]["answer"] == {"value": 0.672, "unit": "", "measure": "E5", "dataset": "E3", "about": "E1"}
    eff = gold["Q2"]["answer"]
    assert eff["verdict"] == "improves" and eff["delta"] == 0.175          # mean of 0.166 and 0.183, half up
    assert eff["counts"] == {"improves": 2, "worsens": 0, "no_difference": 0} and gold["Q2"]["papers"] == ["P1", "P2"]
    assert gold["Q3"] == {"id": "Q3", "type": "near_miss", "answer": {"not_reported": True, "near": "R5"},
                          "not_reported": True, "papers": ["P2"], "facts": ["F1"]}
    md = (tmp_path / "seed" / "papers" / "P1.md").read_text(encoding="utf-8")
    facts = {f["id"]: f for f in _rows(tmp_path / "seed" / "facts.jsonl")}
    nums = [s for s in facts["R1"]["spans"] if s["form"] == "number"]
    assert facts["R1"]["paper"] == "P1" and [md[s["start"]:s["end"]] for s in nums] == ["0.672", "0.672"]
    assert json.loads((tmp_path / "seed" / "world.json").read_text()) == world
    man = json.loads((tmp_path / "dataset" / "manifest.json").read_text())
    assert set(man["dataset_sha256"]) == {"questions.jsonl", "gold.jsonl"}


def test_given_gold_must_match(inputs, tmp_path: Path) -> None:
    world, papers, questions, _ = inputs
    export(world, papers, questions, tmp_path / "s", tmp_path / "d")
    given = _rows(tmp_path / "d" / "gold.jsonl")
    export(world, papers, questions, tmp_path / "s2", tmp_path / "d2", gold=given)     # same gold: passes
    given[0]["answer"]["value"] = 0.671
    with pytest.raises(ExportError, match="recomputed from the facts"):
        export(world, papers, questions, tmp_path / "s3", tmp_path / "d3", gold=given)
    assert not (tmp_path / "d3").exists()                                              # nothing written


def test_refuses_next_to_pfbench_output(inputs, tmp_path: Path) -> None:
    (tmp_path / "seed" / "gold").mkdir(parents=True)
    with pytest.raises(ExportError, match="pfbench"):
        export(*inputs[:3], tmp_path / "seed", tmp_path / "dataset")


def test_not_reported_search_finds_a_leak(inputs, tmp_path: Path) -> None:
    world, papers, questions, _ = inputs
    papers = copy.deepcopy(papers)
    papers["P2"]["text"] += "\nOn Robust04, FlexRank reaches an nDCG@10 of 0.47.\n"
    with pytest.raises(ExportError, match="Q3: P2 may report it"):
        export(world, papers, questions, tmp_path / "s", tmp_path / "d")


def test_misprinted_number_and_unplaced_fact_stop_it(inputs, tmp_path: Path) -> None:
    world, papers, questions, _ = inputs
    papers = copy.deepcopy(papers)
    n = papers["P1"]["numbers"][0]
    papers["P1"]["text"] = papers["P1"]["text"][:n["start"]] + "0.627" + papers["P1"]["text"][n["end"]:]
    papers["P2"]["spans"] = [s for s in papers["P2"]["spans"] if s["id"] != "R3"]
    papers["P2"]["numbers"] = [s for s in papers["P2"]["numbers"] if s["fact"] != "R3"]
    with pytest.raises(ExportError) as e:
        export(world, papers, questions, tmp_path / "s", tmp_path / "d")
    assert any("reads '0.627'" in p for p in e.value.problems)
    assert any("Q2: fact R3 is written nowhere" in p for p in e.value.problems)


def _q(qid: str, t: str, facts: list[str], **spec) -> dict:
    return {"id": qid, "type": t, "facts": facts, "papers": [], "spec": spec}


def test_best_trend_list_conflict_and_ties() -> None:
    w = fixture.world()
    w["facts"] += [fixture.result("R6", "S2", ("method", "E1"), "E3", "E5", 0.701, 0.0, {"depth": 2000}, ["Q9"])]
    got, probs = answer_for(_q("Q4", "best", ["R1", "R2"]), w)
    assert not probs and got == {"winner": "E1", "value": 0.672, "runner_up": "E2", "winner_fact": "R1"}
    got, probs = answer_for(_q("Q5", "trend", ["R6", "R1", "R3"], by="depth"), w)
    assert not probs and got["direction"] == "up" and got["points"] == [[100, 0.672], [1000, 0.689], [2000, 0.701]]
    got, _ = answer_for(_q("Q6", "list", ["R1", "R3", "R2"], of="paper"), w)
    assert got["entities"] == ["P1", "P2"]
    got, probs = answer_for(_q("Q7", "conflict", ["R1", "R3"]), w)
    assert not probs and [v["value"] for v in got["values"]] == [0.672, 0.689]
    _, probs = answer_for(_q("Q8", "best", ["R2", "R4"]), w)
    assert any("tie" in p for p in probs)
    w["facts"][3]["value"] = 0.700                                   # P2's BM25 now beats FlexRank: 1 gain, 1 loss
    _, probs = answer_for(_q("Q2", "effect", ["R1", "R2", "R3", "R4"], method="E1"), w)
    assert any("directions tie" in p for p in probs)
    _, probs = answer_for(_q("Q5", "trend", ["R6", "R1", "R4"], by="depth"), w)
    assert any("differ in subject" in p for p in probs)
    w["facts"][2]["value"] = 0.600                                   # 0.672, 0.600, 0.701: not one way
    _, probs = answer_for(_q("Q5", "trend", ["R6", "R1", "R3"], by="depth"), w)
    assert any("not a trend" in p for p in probs)


def test_effect_margin_and_lower_is_better() -> None:
    w = fixture.world()
    got, probs = answer_for(_q("Q2", "effect", ["R1", "R2", "R3", "R4"], method="E1", margin=0.17), w)
    # the margin only shapes the convenience verdict; both studies are higher, so the gold has no problem
    assert got["counts"] == {"improves": 1, "worsens": 0, "no_difference": 1} and not probs
    assert got["direction"] == "higher" and got["significant"] is None
    w["entities"]["E5"]["fields"]["higher_is_better"] = False
    got, _ = answer_for(_q("Q2", "effect", ["R1", "R2", "R3", "R4"], method="E1"), w)
    assert got["verdict"] == "worsens" and got["direction"] == "higher"      # raw values, not "better"


def test_cli_writes_the_export(tmp_path: Path, capsys) -> None:
    from paperfactory.export.__main__ import main
    d = fixture.write(tmp_path / "in")
    assert main(["--world", str(d / "world.json"), "--papers", str(d / "papers"), "--questions",
                 str(d / "questions.jsonl"), "--seed-out", str(tmp_path / "s"), "--dataset-out",
                 str(tmp_path / "d")]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["questions"] == 3
