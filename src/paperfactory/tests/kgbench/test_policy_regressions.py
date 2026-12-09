"""Regression tests on the recorded pilot artifacts (fixtures/pilot_a_legal, fixtures/pilot_b_taxonomy; plans without
promises). Everything is mocked. The content policy itself is exercised in test_integrity.py."""
import copy
import json
from pathlib import Path

import pytest

from paperfactory.kgbench import benchmark as B
from paperfactory.kgbench import papers as P
from paperfactory.kgbench import study as st
from paperfactory.kgbench import validation as V
from paperfactory.kgbench.llm import Config
from paperfactory.tests.kgbench import v2_studies as S
from paperfactory.tests.kgbench.test_papers import paper_md

FIX = Path(__file__).parent / "fixtures"


def pilot(name: str) -> dict:
    return {k: json.loads((FIX / name / f"{k}.json").read_text()) for k in ("plan", "study", "briefs", "papers")}


@pytest.fixture(scope="module")
def pa():
    return pilot("pilot_a_legal")


@pytest.fixture(scope="module")
def pb():
    return pilot("pilot_b_taxonomy")


def test_g_internal_ids_in_printed_text_are_reported(pb):
    issues = [i for i in st.validate_study(pb["study"]) if i["kind"] == "leak"]
    assert {t for i in issues for t in i["targets"]} == {"N2", "V1", "V2", "X2", "X3"}
    assert all("PaperA" in i["detail"] for i in issues)
    # the recorded plan still carries "Working title:" prefixes (since banned); nothing else is wrong
    assert not [i for i in st.validate_study(pb["study"]) if i["kind"] != "leak" and "Working title" not in i["detail"]]


def test_f_conceptual_worlds_pass_without_numbers_or_promised():
    c = S.conceptual()
    assert c["measurements"] == [] and st.validate_study(c) == []


def test_h_passages_are_exact_substrings_of_the_recorded_papers(pa, pb):
    for p in (pa, pb):
        for doc in p["papers"].values():
            ps = P.passages(doc)
            assert ps and all(doc[x["start"]:x["end"]] == x["text"] for x in ps)


def test_m_public_questions_have_no_category_and_select_caps_factual():
    qs = [{"id": f"Q{i:02d}", "category": "factual" if i < 8 else "synthesis", "question": f"q{i}", "status": "kept",
           "flags": []} for i in range(1, 12)]
    assert all(set(x) == {"id", "question"} for x in V.public_questions(qs))
    gold = [{"question_id": q["id"], "papers_options": [["PaperA"]]} for q in qs]
    picked, _ = B.select(qs, gold, 10)
    assert sum(q["category"] == "factual" for q in picked) == 2 and len(picked) < 10


def writer_for(briefs, log):
    def ask(prompt, effort=None):
        pid = "PaperB" if '"id": "PaperB"' in prompt else "PaperA"
        log.append(pid)
        return paper_md(briefs[pid], "Drip irrigation raised yield by 1.2 t/ha at Site Alpha, a clay field.")
    return ask


def test_n_generate_papers_reuses_unchanged_papers_and_rerenders_tables_for_label_changes(tmp_path):
    study = S.experimental()
    briefs = P.build_briefs(study, {})
    log: list = []
    cfg = Config(out=tmp_path, ask=writer_for(briefs, log), workers=1)
    first = P.generate_papers(briefs, study, cfg)
    assert log == ["PaperA", "PaperB"]
    prev = {"briefs": briefs, "papers": first}
    again = P.generate_papers(briefs, study, cfg, previous=prev)
    assert again == first and log == ["PaperA", "PaperB"]                        # no call
    assert [e["reason"] for e in cfg.events if e["event"] == "reused"] == ["brief unchanged"] * 2
    renamed = copy.deepcopy(study)
    renamed["entities"][0]["name"] = "Drip system"
    new_briefs = P.build_briefs(renamed, {})
    assert P.presentation_only(briefs["PaperA"], new_briefs["PaperA"])
    third = P.generate_papers(new_briefs, renamed, cfg, previous=prev)
    assert log == ["PaperA", "PaperB"] and "Drip system" in third["PaperA"] and "| Drip irrigation" not in third["PaperA"]
    assert third["PaperB"] == first["PaperB"]
    changed = copy.deepcopy(study)
    changed["propositions"][2]["statement"] = "Drip irrigation raised yield by 1.1 t/ha at Site Alpha."
    P.generate_papers(P.build_briefs(changed, {}), changed, cfg, previous=prev)
    assert log == ["PaperA", "PaperB", "PaperA", "PaperB"]                       # knowledge changed: written again
