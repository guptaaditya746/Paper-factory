"""benchmark.py: question checks, gold checks, min_papers, select. No network: cfg.ask is a mock."""
import copy
import json
import re

import pytest

from paperfactory.kgbench import benchmark as B
from paperfactory.kgbench.llm import Config, StageError

from .bench_fixtures import (CONC_LEDGER, CONC_PAPERS, CONC_PLAN, CONC_STUDY, EXP_LEDGER, EXP_PAPERS, EXP_PLAN,
                             EXP_STUDY, reply)


def cfg_for(tmp_path, ask, **kw):
    return Config(out=tmp_path, ask=ask, workers=2, retries=1, **kw)


def questions_ask(cands, seen=None):
    def ask(prompt):
        if seen is not None:
            seen.append(prompt)
        assert "write candidate benchmark questions" in prompt
        return reply({"candidates": cands})
    return ask


def cand(cat, q, targets):
    return {"category": cat, "question": q, "targets": targets}


EXP_CANDS = [
    cand("synthesis", "How do the two trials differ in what they found about biochar and maturity time?", ["PaperA:K02", "PaperB:K11"]),
    cand("citation_fidelity", "Does the later paper state the effect of turning on maturity as the earlier trial supports it?", ["PaperB:K12"]),
    cand("scope_limitations", "Which kinds of feedstock does the first trial leave open?", ["PaperA:K03"]),
    cand("factual", "What does PaperA:K01 report for turning?", ["PaperA:K01"]),
    cand("factual", "What does PaperA say turning did to germination?", ["PaperA:K01"]),
    cand("explanation", "How did the proposition about moisture matter?", ["PaperB:K13"]),
    cand("scope_limitations", "Which kinds of feedstock did the first trial leave open?", ["PaperA:K03"]),
    cand("citation_fidelity", "Does the later paper describe the biochar finding fairly in its summary?", ["PaperB:K11"]),
    cand("weird", "Something else entirely about compost chemistry and ageing?", ["PaperA:K01"]),
]


def test_generate_questions_filters(tmp_path):
    seen = []
    cfg = cfg_for(tmp_path, questions_ask(EXP_CANDS, seen))
    qs = B.generate_questions(EXP_PAPERS, EXP_LEDGER, EXP_STUDY, EXP_PLAN, {"focus": "x"}, cfg)
    assert [q["id"] for q in qs] == ["Q01", "Q02", "Q03"]
    assert qs[1]["targets"] == ["PaperB:K12"]
    # the prompt: published meaning of verified occurrences only, never intended text, options and links present
    p = seen[0]
    assert "PLANNED-SECRET" not in p and "Moisture was not controlled." not in p.split("OCCURRENCES")[1].split("LINKS")[0]
    assert "Biochar piles matured nine days sooner." in p and '"focus": "x"' in p and "compare what the two" in p
    assert "overstated" not in p.split("OCCURRENCES")[1].split("LINKS")[0]
    log = [r for r in cfg.log if r["stage"] == "questions.filter"][0]
    reasons = " ".join(w for r in log["rejected"] for w in r["why"])
    assert "private ids" in reasons and "not verified" in reasons and "near duplicate" in reasons
    assert "unknown category" in reasons and "exactly one attribution" in reasons


def test_private_id_check_flags_real_ids_only():
    ids = B.private_ids(EXP_STUDY, EXP_LEDGER)
    assert {"PaperA", "K01", "E001", "PaperA:K01", "N1", "X1", "V1"} <= ids
    assert B.private_id_hits("What does the proposition say about the paper and a design?", ids) == []
    assert B.private_id_hits("What does paperA say?", ids) == []          # case-sensitive
    assert B.private_id_hits("Compare PaperA with PaperB.", ids) == ["PaperA", "PaperB"]
    assert B.private_id_hits("see K01, then E001.", ids) == ["E001", "K01"]
    assert B.private_id_hits("PaperAB is not PaperA", ids) == ["PaperA"]


def test_short_alphabetic_ids_do_not_flag_words():
    st = {"papers": [{"id": "A"}, {"id": "B"}]}
    assert B.private_id_hits("A study of B cells", B.private_ids(st, EXP_LEDGER) - {"PaperA"}) == []


def test_conceptual_questions_need_no_numbers(tmp_path):
    cands = [cand("conceptual", "What distinguishes an animal-dispersed seed from a wind-dispersed one in the scheme?", ["PaperX:K02"]),
             cand("citation_fidelity", "Does the later paper describe the scheme's treatment of animals fairly?", ["PaperY:K11"]),
             cand("synthesis", "How does the second paper change the top-level classes of the first scheme?", ["PaperX:K01", "PaperY:K12"])]
    cfg = cfg_for(tmp_path, questions_ask(cands))
    qs = B.generate_questions(CONC_PAPERS, CONC_LEDGER, CONC_STUDY, CONC_PLAN, {}, cfg)
    assert len(qs) == 3 and not any(re.search(r"\d", q["question"]) for q in qs)
    assert B.fixed_verdict(qs[1], CONC_LEDGER) == "supported"


def test_min_papers_uses_minimal_combination_not_union():
    # AP1: E001 (PaperA) or E005 (PaperB); AP2: E004 (PaperB) -> PaperB alone covers both
    props = [{"id": "AP1", "evidence_sets": [["E001"], ["E005"]]}, {"id": "AP2", "evidence_sets": [["E004"]]}]
    assert B.papers_for_sets(props, EXP_LEDGER) == (1, [["PaperB"]])
    props = [{"id": "AP1", "evidence_sets": [["E002"]]}, {"id": "AP2", "evidence_sets": [["E004"]]}]
    assert B.papers_for_sets(props, EXP_LEDGER) == (2, [["PaperA", "PaperB"]])
    # joint set across papers, two equally small options
    props = [{"id": "AP1", "evidence_sets": [["E001"], ["E004"]]}]
    assert B.papers_for_sets(props, EXP_LEDGER) == (1, [["PaperA"], ["PaperB"]])


def gold_item(qid, **over):
    g = {"question_id": qid, "reference_answer": "An answer.", "verdict": None,
         "required_propositions": [{"id": "AP1", "meaning": "m", "evidence_sets": [["E002"]]},
                                   {"id": "AP2", "meaning": "m2", "evidence_sets": [["E004"]]}],
         "qualifications": ["only two feedstocks"], "unjustified_conclusions": []}
    return g | over


def gold_ask(by_q, seen=None):
    def ask(prompt):
        if seen is not None:
            seen.append(prompt)
        assert "write the gold answer" in prompt
        ids = re.findall(r'"question_id": "(Q\d+)"', prompt)
        return reply({"gold": [by_q[i] for i in ids if i in by_q]})
    return ask


@pytest.fixture
def exp_qs(tmp_path):
    cfg = cfg_for(tmp_path, questions_ask(EXP_CANDS))
    return B.generate_questions(EXP_PAPERS, EXP_LEDGER, EXP_STUDY, EXP_PLAN, {}, cfg)


def test_generate_gold_ok_and_python_fields(tmp_path, exp_qs):
    seen = []
    by_q = {"Q01": gold_item("Q01"),
            "Q02": gold_item("Q02", verdict="supported", required_propositions=[
                {"id": "AP1", "meaning": "the citing passage", "evidence_sets": [["E005"]]},
                {"id": "AP2", "meaning": "the original", "evidence_sets": [["E001"]]}]),
            "Q03": gold_item("Q03", required_propositions=[{"id": "AP1", "meaning": "m", "evidence_sets": [["E003"]]}])}
    g = {x["question_id"]: x for x in B.generate_gold(exp_qs, EXP_PAPERS, EXP_LEDGER, cfg_for(tmp_path, gold_ask(by_q, seen)))}
    assert g["Q01"]["min_papers"] == 2 and g["Q01"]["papers_options"] == [["PaperA", "PaperB"]]
    assert g["Q01"]["occurrences"] == ["PaperA:K02", "PaperB:K11"] and g["Q01"]["verdict"] is None
    assert g["Q03"]["min_papers"] == 1
    # citation fidelity: verdict from ledger (overstated -> insufficient_support), whatever Haiku wrote
    assert g["Q02"]["verdict"] == "insufficient_support"
    # the prompt carries the fixed verdict, original passages and the surrounding paragraph
    p = "\n".join(seen)
    assert '"fixed_verdict": "insufficient_support"' in p and "original_passages" in p
    assert "Moisture" not in p and "PLANNED-SECRET" not in p


def test_gold_rejects_bare_string_qualifications(tmp_path, exp_qs):
    bad = gold_item("Q03", qualifications="only one feedstock",
                    required_propositions=[{"id": "AP1", "meaning": "m", "evidence_sets": [["E003"]]}])
    cfg = cfg_for(tmp_path, gold_ask({"Q03": bad}))
    assert B.generate_gold([exp_qs[2]], EXP_PAPERS, EXP_LEDGER, cfg) == []
    drop = [r for r in cfg.log if r["stage"] == "gold.dropped"][0]
    assert any("bare string" in f for f in drop["fails"])


def test_gold_rejects_unverified_and_unknown_evidence(tmp_path, exp_qs):
    ledger = copy.deepcopy(EXP_LEDGER)
    assert "E006" in B.ev_index(ledger)                                   # belongs to the unverified occurrence PaperB:K13
    q = exp_qs[2]
    g = gold_item("Q03", required_propositions=[{"id": "AP1", "meaning": "m", "evidence_sets": [["E006"]]}])
    assert any("unverified" in m for m in B.gold_problems(g, q, ledger))
    g = gold_item("Q03", required_propositions=[{"id": "AP1", "meaning": "m", "evidence_sets": [["E999"]]}])
    assert any("does not exist" in m for m in B.gold_problems(g, q, ledger))
    g = gold_item("Q03", required_propositions=[{"id": "AP1", "meaning": "m", "evidence_sets": [["E001"]]}])
    assert any("not among this question's passages" in m for m in B.gold_problems(g, q, ledger))


def test_gold_drop_is_recorded_not_raised_but_crash_propagates(tmp_path, exp_qs):
    bad = gold_item("Q03", reference_answer="  ")
    cfg = cfg_for(tmp_path, gold_ask({"Q03": bad}))
    assert B.generate_gold([exp_qs[2]], EXP_PAPERS, EXP_LEDGER, cfg) == []

    def crash(prompt):
        raise RuntimeError("claude failed 4 times")
    with pytest.raises(RuntimeError):
        B.generate_gold(exp_qs, EXP_PAPERS, EXP_LEDGER, cfg_for(tmp_path / "b", crash))

    def infra(prompt):
        raise StageError("llm", "gateway down")
    with pytest.raises(StageError):
        B.generate_gold(exp_qs, EXP_PAPERS, EXP_LEDGER, cfg_for(tmp_path / "c", infra))


def test_gold_batch_failure_falls_back_to_single_questions(tmp_path, exp_qs):
    good = gold_item("Q03", required_propositions=[{"id": "AP1", "meaning": "m", "evidence_sets": [["E003"]]}])
    calls = []

    def ask(prompt):
        ids = re.findall(r'"question_id": "(Q\d+)"', prompt)
        calls.append(ids)
        out = [good if i == "Q03" else gold_item(i, qualifications="bad") for i in ids]
        return reply({"gold": out})
    got = B.generate_gold(exp_qs, EXP_PAPERS, EXP_LEDGER, cfg_for(tmp_path, ask))
    assert [g["question_id"] for g in got] == ["Q03"]
    assert ["Q03"] in calls


def vq(qid, cat, status, flags=(), ):
    return {"id": qid, "category": cat, "question": f"q {qid}", "status": status, "flags": list(flags)}


def vg(qid, papers):
    return {"question_id": qid, "papers_options": [papers]}


def test_select_only_kept_and_fewer_than_n():
    qs = [vq("Q01", "explanation", "kept"), vq("Q02", "explanation", "rejected"), vq("Q03", "factual", "kept"),
          {"id": "Q04", "category": "factual", "question": "x"}]
    gold = [vg("Q01", ["PaperA"]), vg("Q02", ["PaperA"]), vg("Q03", ["PaperB"]), vg("Q04", ["PaperB"])]
    sq, sg = B.select(qs, gold, 10)
    assert [q["id"] for q in sq] == ["Q01", "Q03"] and [g["question_id"] for g in sg] == ["Q01", "Q03"]
    assert B.select(qs, gold, 0) == ([], [])


def test_select_diversity_and_non_guessable_first():
    qs = [vq("Q01", "explanation", "kept", ["guessable"]), vq("Q02", "explanation", "kept"),
          vq("Q03", "explanation", "kept"), vq("Q04", "factual", "kept"), vq("Q05", "synthesis", "kept")]
    gold = [vg(f"Q0{i}", ["PaperA"] if i < 4 else ["PaperA", "PaperB"]) for i in range(1, 6)]
    sq, _ = B.select(qs, gold, 3)
    assert {q["category"] for q in sq} == {"explanation", "factual", "synthesis"}
    assert "Q01" not in {q["id"] for q in sq}
    sq, _ = B.select(qs, gold, 5)
    assert len(sq) == 5


def test_questions_json_helpers_roundtrip():
    assert json.loads(json.dumps(B.select([], [], 3))) == [[], []]
