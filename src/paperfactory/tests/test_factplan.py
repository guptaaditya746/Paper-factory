"""The writer on the fact planner's output (a frozen copy in tests/data/factplan) with the fake writer (no model):
conversion, tables per difficulty level, the D1-D4 checks, the table-only slot rule, placements."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from paperfactory import checks, factplan, ir, run, tables, writer

SRC = Path(__file__).resolve().parent / "data" / "factplan"


@pytest.fixture(scope="module")
def inp():
    return run.load(SRC)


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    out = tmp_path_factory.mktemp("fp")
    return out, run.run(SRC, out)


def test_planner_folder_is_converted_and_passes_every_input_check(inp) -> None:
    assert factplan.is_fact_plan(SRC)
    assert run.check_input(inp) == []
    assert inp["world"]["papers"]["P1"]["title"].startswith("QuillRank")
    assert "(to be named)" not in inp["world"]["papers"]["P15"]["authors"]
    assert inp["plans"]["P15"]["type"] == "comparison" and inp["plans"]["P15"]["donor"] == "S-comparison-1"
    ids = [t for p in inp["plans"].values() for t in p["tables"]]
    assert len(ids) == len(set(ids))                                   # table ids unique across papers


def test_every_level_is_placed_as_planned(inp) -> None:
    lv = {f: v["level"] for p in inp["levels"].values() for f, v in p.items()}
    assert set(lv.values()) == {"D1", "D2", "D3", "D4"}
    for pid, plan in inp["plans"].items():
        sentence = {pl["fact"] for s in plan["sections"] for para in s["paragraphs"] for pl in para["placements"]
                    if pl["form"] == "sentence"}
        table = {pl["fact"] for s in plan["sections"] for para in s["paragraphs"] for pl in para["placements"]
                 if pl["form"] == "table"}
        for f, v in inp["levels"][pid].items():
            if v["level"] in ("D2", "D3"):
                assert f in table and f not in sentence, (pid, f)
            if v["level"] == "D4":
                assert f in sentence and f not in table, (pid, f)
            if v["level"] == "D1":
                assert f in sentence, (pid, f)


def test_a_d3_row_names_neither_its_dataset_nor_its_setting(inp) -> None:
    w = inp["world"]
    fx = ir.facts_by_id(w)
    for pid, levels in inp["levels"].items():
        for t in inp["plans"][pid]["tables"]:
            for row_text, facts, _ in tables.rows(inp["tables"][t], w):
                for f in facts:
                    if levels.get(f, {}).get("level") == "D3":
                        bad = ir.name(w, fx[f]["dataset"]), *factplan.setting_strings(fx[f].get("setting"))
                        assert not any(b in row_text for b in bad), (f, row_text)


def test_d4_difference_is_computed_by_code(inp) -> None:
    w = inp["world"]
    extra = factplan.extra_slots(w, inp["levels"]["P16"])
    fx = ir.facts_by_id(w)
    lv = inp["levels"]["P16"]
    for k, v in extra.items():
        f = fx[k.removesuffix(".diff")]
        o = fx[lv[f["id"]]["relative_to"]]
        assert abs(float(v) - abs(o["value"] - f["value"])) < 1e-9


def test_fake_writer_papers_pass_marker_gate_places_and_levels(report) -> None:
    out, rep = report
    assert {p: r["status"] for p, r in rep["papers"].items()} == {p: "ok" for p in ("P1", "P15", "P16", "P17", "P19")}
    seen = set()
    for pid, r in rep["papers"].items():
        assert r["placements"]["found"] == r["placements"]["planned"]
        assert all(d["ok"] for d in r["difficulty"]), (pid, r["difficulty"])
        seen |= {d["level"] for d in r["difficulty"]}
        assert not any(r["marker_gate"].values())
        assert json.loads((out / "papers" / f"{pid}.checks.json").read_text(encoding="utf-8"))["difficulty"]
    assert seen == {"D1", "D2", "D3", "D4"}
    assert (out / "input" / "levels.json").exists() and (out / "input" / "plans" / "P1.json").exists()


def test_a_table_only_slot_in_the_text_is_caught(inp) -> None:
    plan = inp["plans"]["P1"]
    sec = next(s for s in plan["sections"] if s["tables"] and s["kind"] == "results")
    ctx = writer.section_ctx(plan, sec, inp["world"], inp["tables"], inp["settings"]["P1"], inp["vocab"],
                             inp["levels"]["P1"])
    d2 = next(f for f, v in inp["levels"]["P1"].items() if v["level"] == "D2")
    probs = checks.slots(f"QuillRank reaches {{{d2}}} here.", ctx)
    assert [p["check"] for p in probs] == ["table-only-slot"]


def test_a_d1_sentence_must_name_system_dataset_and_measure(inp) -> None:
    plan = inp["plans"]["P19"]
    sec = next(s for s in plan["sections"] if any(pl["fact"] == "N1" for para in s["paragraphs"]
                                                 for pl in para["placements"]))
    ctx = writer.section_ctx(plan, sec, inp["world"], inp["tables"], inp["settings"]["P19"], inp["vocab"],
                             inp["levels"]["P19"])
    good = "⟦N1⟧Our run Marlow-Run1 is placed at rank {N1} in the campaign.⟦/N1⟧"
    bad = "⟦N1⟧Our best run is placed at position {N1} overall.⟦/N1⟧"
    assert checks.span_names(good, ctx) == []
    assert [p["check"] for p in checks.span_names(bad, ctx)] == ["span-names"]


def test_difficulty_checks_pass_and_fail_on_hand_made_text() -> None:
    text = ("## 4 Results\n\nOn HarborQA, QuillRank reaches nDCG@10 of 0.512. LanternDense trails QuillRank by "
            "0.104 in MRR@10.\n\n**Table 1.** nDCG@10 on HarborQA (tuning default).\n\n| System | HarborQA |\n"
            "|:---|---:|\n| LanternDense | 0.431 |\n| ForgeT5 | 0.377 |\n| QuillRank | 0.535 |\n")
    need = [["QuillRank"], ["HarborQA"], ["nDCG@10"]]
    specs = [{"fact": "A", "level": "D1", "value": "0.512", "need": need},
             {"fact": "B", "level": "D2", "value": "0.431"},
             {"fact": "C", "level": "D3", "value": "0.377", "avoid": ["HarborQA", "default"]},
             {"fact": "D", "level": "D4", "value": "0.431", "diff": "0.104", "other": "0.535"},
             {"fact": "E", "level": "D2", "value": "0.512"},
             {"fact": "F", "level": "D1", "value": "0.431", "need": need},
             {"fact": "G", "level": "D4", "value": "0.300", "diff": "0.235", "other": "0.535"}]
    got = {r["fact"]: r["ok"] for r in checks.difficulty(text, specs, "X")}
    assert got == {"A": True, "B": True, "C": True, "D": False, "E": False, "F": False, "G": False}
    bad_row = text.replace("| ForgeT5 | 0.377 |", "| ForgeT5 on HarborQA | 0.377 |")
    assert not checks.difficulty(bad_row, specs[2:3], "X")[0]["ok"]


def test_duplicate_facts_collapse_to_the_question_fact() -> None:
    a = {"id": "R1", "kind": "result", "about": {"baseline": "b"}, "dataset": "d", "measure": "m", "value": 0.5,
         "setting": {"t": "x"}}
    b = dict(a, id="R2")
    kept, dropped = factplan.dedupe([a, b], {"R2": {"level": "D3"}})
    assert [f["id"] for f in kept] == ["R2"] and dropped == [{"fact": "R1", "same_as": "R2"}]


def test_donor_specific_headings_become_generic() -> None:
    card = {"id": "x", "sections": [{"title": "Sparse Asymmetric Attention Using Cross-Encoders", "kind": "method"},
                                    {"title": "Empirical Evaluation", "kind": "results"}]}
    assert [s["title"] for s in factplan.generic_card(card)["sections"]] == ["Approach", "Empirical Evaluation"]


def test_forbidden_values_only_for_named_datasets():
    from paperfactory.run import forbidden_values
    ranges = [{"dataset": "TREC DL 2019", "sources": [{"value": 0.14}]},
              {"dataset": "HarborQA", "sources": []}]
    assert forbidden_values(ranges) == [0.14]
    assert forbidden_values(ranges, {"HarborQA"}) == []
    assert forbidden_values(ranges, {"TREC DL 2019"}) == [0.14]


def test_collection_paper_sheet_lists_its_dataset():
    from paperfactory.factplan import settings_sheet
    world = {"entities": {"harborqa": {"id": "harborqa", "kind": "dataset", "name": "HarborQA"}},
             "papers": {"P1": {"studies": []}}, "studies": {},
             "facts": [{"id": "N1", "kind": "count", "group": "collection", "paper": "P1", "of": "harborqa",
                        "field": "queries", "value": 400, "setting": {}}]}
    try:
        sheet = settings_sheet(world, "P1", "collection", 7)
    except KeyError as e:   # paper_facts may need more world fields; then the test fixture is too thin
        raise AssertionError(f"fixture too thin: {e}")
    assert "harborqa" in sheet["datasets"]
