"""benchmark.py: question checks, gold checks, min_papers, select. No network: cfg.ask is a mock."""
import json

from paperfactory.kgbench import benchmark as B

from .bench_fixtures import EXP_LEDGER, EXP_PAPERS, EXP_STUDY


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


# ---------------------------------------------------------------- one result is not asked again and again

def test_select_prefers_new_target_points_and_minimal_gold():
    qs = [vq("Q01", "explanation", "kept") | {"targets": ["PaperA:K01"]},
          vq("Q02", "methodology", "kept") | {"targets": ["PaperA:K01"]},          # same point as Q01
          vq("Q03", "methodology", "kept") | {"targets": ["PaperA:K02"]},
          vq("Q04", "conceptual", "kept", ["gold_not_minimal"]) | {"targets": ["PaperA:K09"]}]
    gold = [vg(f"Q0{i}", ["PaperA"]) for i in range(1, 5)]
    assert [q["id"] for q in B.select(qs, gold, 2)[0]] == ["Q01", "Q03"]          # Q02 repeats Q01's point
    assert [q["id"] for q in B.select(qs, gold, 3)[0]] == ["Q01", "Q02", "Q03"]   # gold that over-asks is released last
    assert len(B.select(qs, gold, 4)[0]) == 4


def test_a_candidate_whose_points_all_have_two_candidates_is_dropped(tmp_path):
    from paperfactory.kgbench.llm import Config
    from paperfactory.tests.kgbench import v2_studies as S
    study = S.experimental()
    words = ["soil", "water", "yield", "season", "weeds"]
    cands = [{"category": "explanation", "question": f"How does {w} change under drip irrigation {n}?", "targets": ["PaperA:K03"]}
             for n, w in enumerate(words[:3])]
    cands += [{"category": "factual", "question": "Which weeds dominate flooded tomato plots?", "targets": ["PaperA:K03", "PaperA:K04"]}]
    cfg = Config(out=tmp_path, ask=lambda p: json.dumps({"candidates": cands}))
    out = B.generate_questions_qf({"PaperA": "text"}, study, {}, cfg)
    assert [q["question"] for q in out] == [cands[0]["question"], cands[1]["question"], cands[3]["question"]]
    rejected = next(r for r in cfg.log if r.get("stage") == "questions.filter")["rejected"]
    assert len(rejected) == 1 and "the same result asked again" in rejected[0]["why"][0]


# ---------------------------------------------------------------- numbers of a gold item must be in its evidence

def test_numbers_of_a_gold_item_must_stand_in_each_of_its_evidence_sets():
    """Regression (simplified_legal_002 Q15): an essential qualification said "only 19 queries" and cited a sentence
    without that number."""
    g = gold_item("Q03", required_propositions=[
        {"id": "AP1", "meaning": "Turning raised the germination index from 0.61 to 0.82, a gain of 0.21.", "evidence_sets": [["E001"]]},
        {"id": "AP2", "meaning": "Maturity came nine days sooner, after 20 days.", "evidence_sets": [["E002"], ["E004"]]}],
        essential_qualifications=[{"text": "Only 19 piles were studied.", "evidence_sets": [["E003"]]}])
    bad = B.unsupported_numbers(g, EXP_LEDGER, EXP_PAPERS)
    assert bad == ["AP2 states 20 but its evidence ['E002'] does not",
                   "essential qualification 1 states 19 but its evidence ['E003'] does not"]
    ok = gold_item("Q03", required_propositions=[
        {"id": "AP1", "meaning": "The index rose by 0.21 (to 82%) in 2 of 3 runs.", "evidence_sets": [["E001"]]}])
    assert B.unsupported_numbers(ok, EXP_LEDGER, EXP_PAPERS) == []       # difference, percentage, counts up to 10


def test_a_table_row_counts_with_its_header_and_caption():
    doc = "# T\n\n## Results\n\n**Table 1.** Hit rate at 25 by method.\n\n| Method | narrow (n = 74) | broad |\n|---|---|---|\n| whole | 0.42 | 0.88 |\n"
    row = "| whole | 0.42 | 0.88 |"
    e = {"id": "E1", "paper_id": "PaperA", "quote": row, "start": doc.index(row), "end": doc.index(row) + len(row)}
    assert B.evidence_text(e, {"PaperA": doc}).splitlines()[:2] == ["**Table 1.** Hit rate at 25 by method.", "| Method | narrow (n = 74) | broad |"]
    g = gold_item("Q03", required_propositions=[{"id": "AP1", "meaning": "On the 74 narrow items the hit rate at 25 was 0.42, not 0.3.",
                                                  "evidence_sets": [["E1"]]}])
    assert B.unsupported_numbers(g, {"evidence": [e]}, {"PaperA": doc}) == ["AP1 states 0.3 but its evidence ['E1'] does not"]


def test_implication_is_a_question_category(tmp_path):
    """Recorded in simplified_legal_003: two candidates about practical implications came back with the category
    "implication" (the world now has Implication points) and were dropped as an unknown category."""
    from paperfactory.kgbench.llm import Config, prompt
    from paperfactory.tests.kgbench import v2_studies as S
    cands = [{"category": "implication", "question": "What should a grower check before switching to drip irrigation?",
              "targets": ["PaperA:K06"]}]
    cfg = Config(out=tmp_path, ask=lambda p: json.dumps({"candidates": cands}))
    assert [q["category"] for q in B.generate_questions_qf({"PaperA": "text"}, S.experimental(), {}, cfg)] == ["implication"]
    assert all(c in prompt("questions_from_papers")[0] for c in B.CATEGORIES)
