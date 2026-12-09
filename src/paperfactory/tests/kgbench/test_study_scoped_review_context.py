"""The scoped re-review must show the reviewer every item of a paper whose requirements it is asked to judge.

Recorded Pilot B failures (runs/kgbench/pilot_b_taxonomy_r3/_r4/_r5; fixtures pilot_b_taxonomy_r2/_r3): after a repair the
review saw only the touched items yet judged all contribution requirements of the touched papers, and reported
`contribution_absent` for contributions that the untouched items satisfied (resolved, then 'reintroduced' / 'open').
No model call: the prompt input is built and inspected.
"""
import json
from pathlib import Path

from paperfactory.kgbench import study as st

FX = Path(__file__).parent / "fixtures"


def load(d, name):
    return json.loads((FX / d / name).read_text(encoding="utf-8"))


def own(study, paper):
    return {x["id"] for t in ("propositions", "designs") for x in study[t] if x.get("paper") == paper}


def check(study, ops):
    touched = st.touched_ids(study, ops)
    new = st.apply_ops(study, ops)
    scope = (touched | set(st.dependents(new, touched))) & st.all_ids(new)
    items = st.review_items(new, scope)
    by_req = {r["paper"] for r in st.requirements(new) if r["id"] in items["requirements_under_review"]}
    shown = {p["id"] for p in items["propositions"] + items["context_propositions"]} | {d["id"] for d in items["designs"]}
    assert by_req
    for paper in by_req:
        assert own(new, paper) <= shown | set(items["under_review"]), f"{paper}: items hidden from the reviewer"
    return items, new, scope


def test_r3_round3_paperC_items_are_all_shown_when_its_contribution_is_judged():
    """r3 round 3: ops on K15 (PaperB) and K35 (PaperC); PaperC.contribution was 'reintroduced' with PaperC's other items hidden."""
    v2, ops = load("pilot_b_taxonomy_r3", "v2.json")["study"], load("pilot_b_taxonomy_r3", "ops_3.json")["ops"]
    items, new, scope = check(v2, ops)
    assert "PaperC.contribution" in items["requirements_under_review"]
    hidden_before = own(new, "PaperC") - scope                       # what the old input left out
    assert hidden_before                                            # the bug situation really occurs in the recording
    context = {p["id"] for p in items["context_propositions"]}
    assert {i for i in hidden_before if i.startswith("K")} <= context


def test_r2_round1_every_touched_paper_is_fully_shown():
    v0, ops = load("pilot_b_taxonomy_r2", "v0.json")["study"], load("pilot_b_taxonomy_r2", "ops_1.json")["ops"]
    check(v0, ops)


def test_recorded_studies_every_single_item_scope_lists_all_items_of_its_paper():
    for d, name in (("pilot_b_taxonomy_r2", "v1.json"), ("pilot_b_taxonomy_r3", "v2.json"), ("pilot_b_taxonomy_r3", "v3.json")):
        study = load(d, name)["study"]
        for p in study["propositions"]:
            items = st.review_items(study, {p["id"]})
            shown = {x["id"] for x in items["propositions"] + items["context_propositions"]}
            assert {x["id"] for x in study["propositions"] if x.get("paper") == p["paper"]} <= shown


def test_full_review_is_unchanged():
    v0 = load("pilot_b_taxonomy_r2", "v0.json")["study"]
    items = st.review_items(v0, None)
    assert items["context_propositions"] == [] and len(items["propositions"]) == len(v0["propositions"])
