"""benchmark.py: question checks, gold checks, min_papers, select. No network: cfg.ask is a mock."""
import json

from paperfactory.kgbench import benchmark as B

from .bench_fixtures import EXP_LEDGER, EXP_STUDY


def test_private_id_check_flags_real_ids_only():
    ids = B.private_ids(EXP_STUDY, EXP_LEDGER)
    assert {"PaperA", "K01", "E001", "N1", "X1", "V1"} <= ids
    assert B.private_id_hits("What does the proposition say about the paper and a design?", ids) == []
    assert B.private_id_hits("What does paperA say?", ids) == []          # case-sensitive
    assert B.private_id_hits("Compare PaperA with PaperB.", ids) == ["PaperA", "PaperB"]
    assert B.private_id_hits("see K01, then E001.", ids) == ["E001", "K01"]
    assert B.private_id_hits("PaperAB is not PaperA", ids) == ["PaperA"]


def test_short_alphabetic_ids_do_not_flag_words():
    st = {"papers": [{"id": "A"}, {"id": "B"}]}
    assert B.private_id_hits("A study of B cells", B.private_ids(st, EXP_LEDGER) - {"PaperA"}) == []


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


def test_gold_problems_checks_evidence_exists_and_shapes():
    q = {"id": "Q03", "category": "scope_limitations", "targets": []}
    assert B.gold_problems(gold_item("Q03"), q, EXP_LEDGER) == []
    g = gold_item("Q03", required_propositions=[{"id": "AP1", "meaning": "m", "evidence_sets": [["E999"]]}])
    assert any("does not exist" in m for m in B.gold_problems(g, q, EXP_LEDGER))
    assert any("bare string" in m for m in B.gold_problems(gold_item("Q03", qualifications="one"), q, EXP_LEDGER))
    assert any("reference_answer" in m for m in B.gold_problems(gold_item("Q03", reference_answer=" "), q, EXP_LEDGER))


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
