"""Gold semantics (question-first path): evidence AND/OR, citation fidelity needs both papers, essential vs optional
statements, one focused repair, cross-paper records, public files. Real recorded gold of the first curated run
(fixtures/curated_b_run2/run2_gold.json: Q21 citation fidelity, Q06 and Q01 conceptual/scope, Q14) is used where possible."""
import json
import re
from pathlib import Path

from paperfactory.kgbench import benchmark as B
from paperfactory.kgbench import papers as P
from paperfactory.kgbench import validation as V
from paperfactory.kgbench.llm import Config

from .bench_fixtures import EXP_PAPERS, reply

REAL = json.loads((Path(__file__).parent / "fixtures/curated_b_run2/run2_gold.json").read_text())
paper_of = lambda r: r.partition(":")[0]                                              # noqa: E731
POINTS = {"PaperC:K31": {"paper": "PaperC", "role": "attribution", "cites_paper": "PaperB", "planned": "x"},
          "PaperB:K17": {"paper": "PaperB", "role": "original", "planned": "y"}}


def spans_of(rec):
    out = {}
    for ref, quote in rec["quotes"].items():
        pid, _, pas = ref.partition(":")
        out.setdefault(pid, {})[pas] = {"id": pas, "text": quote, "section": "s", "start": 0, "end": len(quote)}
    return out


def as_raw(rec, **over):
    g = {"question_id": rec["question"]["id"], "answerable": True, "reference_answer": rec["reference_answer"],
         "verdict": rec["verdict"], "required_propositions": rec["required_propositions"],
         "essential_qualifications": [{"text": t, "evidence_sets": [[next(iter(rec["quotes"]))]]} for t in rec["qualifications"]],
         "optional_context": [], "unjustified_conclusions": rec["unjustified_conclusions"],
         "question_review": {**{k: True for k in B.REVIEW_CHECKS}, "issues": [], "revised_question": None}}
    return {**g, **over}


# ---------------------------------------------------------------- evidence: inner = AND, outer = OR

def test_recorded_q21_put_the_cited_and_the_citing_paper_in_separate_alternatives():
    props = REAL["Q21"]["required_propositions"]
    assert [{paper_of(r) for r in s} for s in props[0]["evidence_sets"]] == [{"PaperB"}, {"PaperC"}]    # the defect
    why = B.fidelity_problems(props, "PaperC", "PaperB", paper_of)
    assert len(why) == 1 and "both the citing paper (PaperC) and the cited paper (PaperB)" in why[0]


def test_corrected_q21_joint_sets_pass_and_either_paper_alone_fails():
    props = [{"id": p["id"], "evidence_sets": [[ref for s in p["evidence_sets"] for ref in s[:1]][:2]]}
             for p in REAL["Q21"]["required_propositions"]]
    # one AND set per proposition: the first passage of each alternative (one from PaperB, one from PaperC)
    props = [{"id": p["id"], "evidence_sets": [[s[0] for s in p["evidence_sets"]]]} for p in REAL["Q21"]["required_propositions"]]
    assert all({paper_of(r) for r in p["evidence_sets"][0]} == {"PaperB", "PaperC"} for p in props)
    assert B.fidelity_problems(props, "PaperC", "PaperB", paper_of) == []
    citing_only = [{"id": "AP1", "evidence_sets": [["PaperC:P056"]]}]
    cited_only = [{"id": "AP1", "evidence_sets": [["PaperB:P109"]]}]
    assert B.fidelity_problems(citing_only, "PaperC", "PaperB", paper_of)
    assert B.fidelity_problems(cited_only, "PaperC", "PaperB", paper_of)
    # a single alternative that is joint is enough even if another alternative is also joint
    both = [{"id": "AP1", "evidence_sets": [["PaperB:P109", "PaperC:P056"], ["PaperB:P110", "PaperC:P057"]]}]
    assert B.fidelity_problems(both, "PaperC", "PaperB", paper_of) == []
    # the rule is per answer path (all propositions together): a joint proposition plus a citing-only one still reads both
    mixed = [both[0], {"id": "AP2", "evidence_sets": [["PaperC:P057"]]}]
    assert B.fidelity_problems(mixed, "PaperC", "PaperB", paper_of) == []
    assert B.fidelity_problems([{"id": "AP1", "evidence_sets": [["PaperC:P057"]]}, mixed[1]], "PaperC", "PaperB", paper_of)


def test_gold_check_rejects_recorded_q21_evidence_and_names_the_fix():
    rec = REAL["Q21"]
    q = {**rec["question"]}
    raw = as_raw(rec)
    f = B._qf_gold_item({q["id"]: q}, spans_of(rec), POINTS)(raw)
    assert f and "citing paper (PaperC)" in f[0] and "ONE inner evidence set" in f[0]
    fixed = as_raw(rec, required_propositions=[
        {**p, "evidence_sets": [[s[0] for s in p["evidence_sets"]]]} for p in rec["required_propositions"]])
    assert [x for x in B._qf_gold_item({q["id"]: q}, spans_of(rec), POINTS)(fixed) if "citing paper" in x] == []


def test_question_level_sufficiency_uses_the_fewest_papers_over_alternatives():
    ev = {"E1": {"paper_id": "A"}, "E2": {"paper_id": "B"}, "E3": {"paper_id": "A"}, "E4": {"paper_id": "B"}}
    led = {"evidence": [{"id": k, **v} for k, v in ev.items()]}
    props = [{"id": "AP1", "evidence_sets": [["E1"], ["E2"]]}, {"id": "AP2", "evidence_sets": [["E3", "E4"]]}]
    low, options = B.papers_for_sets(props, led)
    assert low == 2 and options == [["A", "B"]]              # AP2 needs both (AND): no alternative gets below two
    props = [{"id": "AP1", "evidence_sets": [["E1"], ["E2"]]}, {"id": "AP2", "evidence_sets": [["E3"], ["E4"]]}]
    assert B.papers_for_sets(props, led) == (1, [["A"], ["B"]])


# ---------------------------------------------------------------- required, essential, optional

def test_reference_answer_sentence_without_an_item_is_flagged_on_recorded_q06():
    rec = REAL["Q06"]
    g = as_raw(rec)
    bare = B.unsupported_answer_sentences(g)
    assert bare == ["Sessions of queries are also excluded, since the definition applies to single queries."]
    g["optional_context"] = [{"text": "Sessions of queries are also excluded, since the definition applies to single queries.",
                              "evidence_sets": [["PaperA:P033"]]}]
    assert B.unsupported_answer_sentences(g) == []             # now it is an item with evidence, so it is allowed


def test_recorded_answers_that_follow_their_items_pass():
    assert B.unsupported_answer_sentences(as_raw(REAL["Q01"])) == []


def test_gold_check_requires_evidence_for_every_essential_qualification_and_optional_item():
    rec = REAL["Q01"]
    q = rec["question"]
    sp = spans_of(rec)
    chk = B._qf_gold_item({q["id"]: q}, sp, {})
    ok = as_raw(rec)
    assert chk(ok) == []
    bad = as_raw(rec, essential_qualifications=[{"text": "The test may be uncertain.", "evidence_sets": []}])
    assert any("essential_qualifications[0]" in x for x in chk(bad))
    bad = as_raw(rec, optional_context=[{"text": "Extra.", "evidence_sets": [["PaperA:P999"]]}])
    assert any("P999" in x and "does not exist" in x for x in chk(bad))
    legacy = {k: v for k, v in ok.items() if k not in ("essential_qualifications", "optional_context")}
    assert any("essential_qualifications must be a list" in x for x in chk(legacy))


def test_optional_context_is_never_scored_and_qualifications_keep_their_evidence():
    rec = REAL["Q14"]
    raw = as_raw(rec, optional_context=[{"text": "The reference taxonomy left 0.120 unplaced.", "evidence_sets": [["PaperB:P109"]]}],
                 required_propositions=rec["required_propositions"][1:])
    ledger = B.qf_ledger({"PaperB": "x"}, [], spans_of(rec))
    B.add_refs(ledger, spans_of(rec), B.gold_refs(raw))
    q = {**rec["question"], "targets": []}
    g = B._qf_finish(raw, q, ledger)
    assert [p["id"] for p in g["required_propositions"]] == ["AP2", "AP3", "AP4"]
    assert g["optional_context"][0]["evidence_sets"] and g["essential_qualifications"][0]["evidence_sets"]
    cmp_gold = {"required_propositions": [{"id": p["id"], "meaning": p["meaning"]} for p in g["required_propositions"]]}
    assert "0.120" not in json.dumps(cmp_gold)                  # the compare call sees required propositions only


# ---------------------------------------------------------------- one focused repair, cross-paper, public files

def qf_setup():
    spans = {pid: {x["id"]: x for x in P.passages(t)} for pid, t in EXP_PAPERS.items()}
    refs = [f"PaperA:{x}" for x in list(spans["PaperA"])[:4]]
    raw = {"question_id": "Q01", "answerable": True, "reference_answer": "Biochar shortens maturity.", "verdict": None,
           "required_propositions": [{"id": "AP1", "meaning": "Biochar shortens maturity.", "evidence_sets": [[refs[0]]]}],
           "essential_qualifications": [], "optional_context": [], "unjustified_conclusions": []}
    ledger = B.qf_ledger(EXP_PAPERS, [raw], spans)
    q = {"id": "Q01", "category": "explanation", "targets": [], "question": "What does biochar do to maturity time?"}
    return spans, refs, raw, ledger, q


class RepairMock:
    def __init__(self, judge_unsupported_first=True, repaired_ref=None):
        self.prompts, self.first, self.repaired_ref = [], judge_unsupported_first, repaired_ref

    def __call__(self, p):
        self.prompts.append(p)
        if "answer each question using only the papers" in p:
            return reply({"answers": [{"id": "Q01", "answer": "A1", "quotes": [], "verdict": None}]})
        if "compare an answer with a list" in p:
            return reply({"results": [{"id": "Q01", "coverage": [{"id": "AP1", "covered": "yes"}],
                                       "verdict_agreement": "not_applicable", "contradicts_gold": False}]})
        if "judge whether a gold answer" in p:
            bad = self.first and "REPAIRED-TEXT" not in p
            return reply({"results": [{"id": "Q01", "unambiguous": True, "gold_supported_by_passages": not bad,
                                       "qualifications_needed_kept": True, "minimal": True, "not_needed": [],
                                       "note": "the answer adds a fact" if bad else "ok"}]})
        if "repair one gold answer" in p:
            return reply({"question_id": "Q01", "answerable": True, "reference_answer": "REPAIRED-TEXT",
                          "verdict": None, "required_propositions": [{"id": "AP1", "meaning": "REPAIRED-TEXT",
                                                                       "evidence_sets": [[self.repaired_ref]]}],
                          "essential_qualifications": [], "optional_context": [], "unjustified_conclusions": []})
        if "from general knowledge" in p:
            return reply({"answers": [{"id": "Q01", "answer": "guess", "verdict": None}]})
        raise AssertionError(p[:80])


def run_qf(tmp_path, mock):
    spans, refs, raw, ledger, q = qf_setup()
    mock.repaired_ref = refs[1]
    gold = [B._qf_finish(raw, q, ledger)]
    cfg = Config(out=tmp_path, ask=mock, workers=1, retries=0)
    return V.validate_benchmark(EXP_PAPERS, [q], gold, ledger, cfg), cfg, ledger


def test_unsupported_gold_gets_exactly_one_repair_and_new_evidence_enters_the_ledger(tmp_path):
    mock = RepairMock()
    out, cfg, old_ledger = run_qf(tmp_path, mock)
    row = out["questions"][0]
    assert row["status"] == "kept" and "gold_repaired" in row["flags"]
    assert len([p for p in mock.prompts if "repair one gold answer" in p]) == 1
    assert out["gold"][0]["reference_answer"] == "REPAIRED-TEXT"
    assert len(out["ledger"]["evidence"]) == len(old_ledger["evidence"]) + 1          # the repair cited a new passage
    sent = next(p for p in mock.prompts if "repair one gold answer" in p)
    assert "=== PaperB ===" not in sent                                                # only the cited paper's sections


def test_gold_still_unsupported_after_the_repair_goes_to_the_private_queue_not_released(tmp_path):
    mock = RepairMock()
    mock.first = True
    orig = mock.__call__

    def always_bad(p):
        return orig(p.replace("REPAIRED-TEXT", "x")) if "judge whether a gold answer" in p else orig(p)
    out, cfg, _ = run_qf(tmp_path, type("M", (), {"__call__": lambda self, p: always_bad(p), "prompts": mock.prompts,
                                                  "repaired_ref": None})())
    row = out["questions"][0]
    assert row["status"] == "needs_review" and len(out["review_queue"]) == 1
    assert V.public_questions(out["questions"]) == [] and out["report"]["counts"]["needs_review"] == 1
    assert len([p for p in mock.prompts if "repair one gold answer" in p]) == 1


class MinimalMock(RepairMock):
    """The judge finds AP2 not asked for; the repair moves it to optional context (or, with `stubborn`, returns the
    gold unchanged, as the recorded repair of simplified_legal_002 did for Q09, Q19, Q21 and Q22)."""

    def __init__(self, stubborn=False, loose_number=False):
        super().__init__(judge_unsupported_first=False)
        self.stubborn, self.loose = stubborn, loose_number

    @staticmethod
    def items(p):
        return json.JSONDecoder().raw_decode(p.split("\nITEMS\n", 1)[1].lstrip())[0]

    def __call__(self, p):
        if "compare an answer with a list" in p:
            self.prompts.append(p)
            ids = [r["id"] for r in self.items(p)[0]["gold"]["required_propositions"]]
            return reply({"results": [{"id": "Q01", "coverage": [{"id": i, "covered": "yes"} for i in ids],
                                       "verdict_agreement": "not_applicable", "contradicts_gold": False}]})
        if "judge whether a gold answer" in p:
            self.prompts.append(p)
            over = len(self.items(p)[0]["gold"]["required_propositions"]) > 1
            return reply({"results": [{"id": "Q01", "unambiguous": True, "gold_supported_by_passages": True,
                                       "qualifications_needed_kept": True, "minimal": not over,
                                       "not_needed": ["AP2"] if over else [], "note": "AP2 is a result; the question asks how." if over else "ok"}]})
        if "repair one gold answer" in p:
            self.prompts.append(p)
            g = json.loads(p.split("\nGOLD\n", 1)[1].split("\n\nPROBLEM", 1)[0])
            if not self.stubborn:
                g["optional_context"] = g["required_propositions"][1:]
                g["optional_context"] = [{"text": x["meaning"], "evidence_sets": x["evidence_sets"]} for x in g["optional_context"]]
                g["required_propositions"] = g["required_propositions"][:1]
            if self.loose:
                g["required_propositions"][0]["meaning"] = "Biochar shortens maturity by 37 days."
            return reply(g)
        return super().__call__(p)


def run_minimal(tmp_path, mock):
    spans, refs, raw, ledger, q = qf_setup()
    raw["required_propositions"].append({"id": "AP2", "meaning": "The index was high.", "evidence_sets": [[refs[1]]]})
    ledger = B.qf_ledger(EXP_PAPERS, [raw], spans)
    gold = [B._qf_finish(raw, q, ledger)]
    return V.validate_benchmark(EXP_PAPERS, [q], gold, ledger, Config(out=tmp_path, ask=mock, workers=1, retries=0))


def test_gold_that_asks_for_more_than_the_question_gets_the_one_repair(tmp_path):
    mock = MinimalMock()
    out = run_minimal(tmp_path, mock)
    row, g = out["questions"][0], out["gold"][0]
    assert row["status"] == "kept" and "gold_repaired" in row["flags"] and "gold_not_minimal" not in row["flags"]
    assert [p["id"] for p in g["required_propositions"]] == ["AP1"] and g["optional_context"][0]["text"] == "The index was high."
    sent = [p for p in mock.prompts if "repair one gold answer" in p]
    assert len(sent) == 1 and "asks for more than the question" in sent[0] and "['AP2']" in sent[0]
    assert out["report"]["per_question"]["Q01"]["judge"]["minimal"] is True       # the judgement after the repair


def test_gold_still_not_minimal_after_the_one_repair_is_flagged_and_released_last(tmp_path):
    mock = MinimalMock(stubborn=True)
    out = run_minimal(tmp_path, mock)
    row = out["questions"][0]
    assert row["status"] == "kept" and "gold_not_minimal" in row["flags"]         # recorded, not silently accepted
    assert len([p for p in mock.prompts if "repair one gold answer" in p]) == 1   # and no second repair
    assert "gold_not_minimal" not in V.BLOCKING_FLAGS


def test_number_missing_from_the_evidence_after_the_repair_goes_to_the_review_queue(tmp_path):
    out = run_minimal(tmp_path, MinimalMock(loose_number=True))
    row = out["questions"][0]
    assert row["status"] == "needs_review" and "evidence_numbers_missing" in row["reasons"][0]
    assert V.public_questions(out["questions"]) == []


def test_cross_paper_record_separates_relevant_needed_to_answer_and_needed_to_verify():
    ledger = {"evidence": [{"id": "E1", "paper_id": "A"}, {"id": "E2", "paper_id": "B"}]}
    g = {"required_propositions": [{"id": "AP1", "evidence_sets": [["E1"]]}, {"id": "AP2", "evidence_sets": [["E2"]]}]}
    q = {"category": "synthesis"}
    assert V.cross_paper_record(q, g, ledger)["needed_to_answer"] == "inconclusive"            # no subset check yet
    alt = {"required_propositions": [{"id": "AP1", "evidence_sets": [["E1"], ["E2"]]}]}
    assert V.cross_paper_record(q, alt, ledger)["needed_to_answer"] == "no"                    # one paper's passage suffices
    one = {"paper": "A", "coverage": {"AP1": "yes", "AP2": "yes"}, "contradicts": False}
    assert V.cross_paper_record(q, g, ledger, one)["needed_to_answer"] == "no"                 # one paper sufficed
    two = {"paper": "A", "coverage": {"AP1": "yes", "AP2": "no"}, "contradicts": False}
    rec = V.cross_paper_record(q, g, ledger, two)
    assert rec["needed_to_answer"] == "yes" and rec["relevant_in"] == ["A", "B"] and rec["tested_paper"] == "A"
    unclear = {"paper": "A", "coverage": {"AP1": "no", "AP2": "no"}, "contradicts": False}     # a miss inside paper A
    assert V.cross_paper_record(q, g, ledger, unclear)["needed_to_answer"] == "inconclusive"
    fid = V.cross_paper_record({"category": "citation_fidelity"}, g, ledger)
    assert fid["needed_to_verify"] is True and fid["needed_to_answer"] == "not_applicable"
    solo = {"required_propositions": [{"id": "AP1", "evidence_sets": [["E1"]]}]}
    assert V.cross_paper_record(q, solo, ledger)["needed_to_answer"] == "no"                   # all evidence in one paper
    assert V.best_single_paper(g, ledger) == "A"


def test_near_paraphrase_needs_the_same_category_and_the_same_propositions():
    a = {"category": "explanation"}
    ga = {"required_propositions": [{"id": "AP1", "meaning": "Biochar shortens maturity by nine days.", "evidence_sets": [["E1"]]},
                                    {"id": "AP2", "meaning": "It needs no extra water.", "evidence_sets": [["E2"]]}]}
    gb = {"required_propositions": [{"id": "AP1", "meaning": "Biochar shortens maturity by nine days.", "evidence_sets": [["E9"]]},
                                    {"id": "AP2", "meaning": "Other.", "evidence_sets": [["E2"]]}]}
    assert V.near_paraphrase(a, a, ga, gb) is True
    assert V.near_paraphrase(a, {"category": "synthesis"}, ga, gb) is False                    # same evidence, other reasoning
    gc = {"required_propositions": [{"id": "AP1", "meaning": "Biochar shortens maturity by nine days.", "evidence_sets": [["E1"]]},
                                    {"id": "AP2", "meaning": "Costs fell.", "evidence_sets": [["E7"]]},
                                    {"id": "AP3", "meaning": "Yield rose.", "evidence_sets": [["E8"]]}]}
    assert V.near_paraphrase(a, a, ga, gc) is False                                            # only 1 of 3 restated


def test_public_files_carry_only_id_and_question(tmp_path):
    pub = tmp_path / "public"
    pub.mkdir()
    gold = [{"question_id": "Q01", "reference_answer": "A long reference answer that repeats nothing of the public text.",
             "required_propositions": [{"id": "AP1", "meaning": "A long proposition sentence about biochar maturity timing."}]}]
    (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": "What does the category boundary do?"}]))
    (pub / "README.md").write_text("# Synthetic collection\n\nAll papers here are synthetic.\n")
    assert V.check_public(pub, gold) == []                      # the word "category" is fine inside a question
    (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": "q?", "category": "synthesis"}]))
    assert any("only id and question" in x for x in V.check_public(pub, gold))
    (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": "See PaperA:P012 for it?"}]))
    assert V.check_public(pub, gold)
    (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": "Does E012 hold?"}]))
    assert V.check_public(pub, gold) == []                  # E012 is not an id of this run
    cited = [{**gold[0], "required_propositions": [{**gold[0]["required_propositions"][0], "evidence_sets": [["E012"]]}]}]
    assert V.check_public(pub, cited)                       # but it is when the gold cites it
    (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": "Fine?"}]))
    (pub / "README.md").write_text("min_papers: 2, verdict supported")
    assert len(V.check_public(pub, gold)) >= 2
    (pub / "README.md").write_text("ok")
    (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": gold[0]["reference_answer"]}]))
    assert any("repeats gold" in x for x in V.check_public(pub, gold))
    assert re.search("x", "x")


# ---------------------------------------------------------------- natural, standalone questions

def test_vague_referent_regex_on_the_recorded_fixture_questions():
    q = {k: REAL[k]["question"]["question"] for k in REAL}
    assert B.vague_referents(q["Q06"]) == []                # topic nicknames are left to the question review
    assert B.vague_referents(q["Q14"]) == ["the study"]
    assert B.vague_referents("What did the later study find, and does the proposed approach hold?") == [
        "the later study", "the proposed approach"]
    assert B.vague_referents('Does "Heat Loss in Small Heaps" describe the earlier trial fairly?') == []      # a quoted title identifies it
    assert B.vague_referents("Which turning schedule kept small heaps above 55 degrees longest?") == []
    assert B.vague_referents("How is a category boundary decided in a taxonomy of ambiguous queries?") == []


def test_question_review_requires_a_rewrite_exactly_when_needed():
    ok = {**{k: True for k in B.REVIEW_CHECKS}, "issues": [], "revised_question": None}
    q = {"id": "Q01", "category": "explanation"}
    assert B._review_problems({"question_review": ok}, q) == []
    assert B._review_problems({"question_review": ok}, {**q, "source_referents": ["the later study"]})        # rewrite needed
    bad = {**ok, "natural": False, "issues": ["presupposes a finding"]}
    assert B._review_problems({"question_review": bad}, q)                                                  # false check, no rewrite
    assert B._review_problems({"question_review": {**bad, "revised_question": "Why do heaps cool early?"}}, q) == []
    assert B._review_problems({"question_review": {**bad, "revised_question": "What does the later study show?"}}, q)
    assert B._review_problems({"question_review": {**ok, "revised_question": "An unneeded rewrite?"}}, q)    # null when fine
    assert B._review_problems({"question_review": {**bad, "revised_question": "See PaperA for why?"}}, q)
    assert B._review_problems({}, q)


def test_revised_question_replaces_the_candidate_and_keeps_the_original():
    cands = [{"id": "Q01", "question": "What does the taxonomy paper claim?"}, {"id": "Q02", "question": "Fine?"}]
    rev = {"Q01": {"revised_question": " What decides a category boundary? ", "issues": ["vague referent"]},
           "Q02": {"revised_question": None, "issues": []}}
    out = B.apply_revisions(cands, rev)
    assert out[0]["question"] == "What decides a category boundary?" and out[0]["original_question"] == cands[0]["question"]
    assert out[1] == cands[1] and cands[0]["question"].startswith("What does the taxonomy")


def test_quoted_titles_do_not_make_two_questions_duplicates():
    t = '"Competing Cuts: Comparing Alternative Taxonomies of Ambiguous Intent" and "Drawing the Lines: A Taxonomy of Ambiguous Search Intents"'
    a = f"Does the comparison titled {t} describe the overlap rule fairly, including the nested case?"
    b = f"Does the comparison titled {t} describe the categories as explicit in their boundaries?"
    assert B.jaccard(a, b) < B.JACCARD_MAX


def _g(qid, revised=None, issues=(), ans="old"):
    ok = {k: True for k in B.REVIEW_CHECKS}
    return {"question_id": qid, "reference_answer": ans,
            "question_review": {**ok, "issues": list(issues), "revised_question": revised}}


def test_rewritten_question_gets_new_gold_and_the_old_gold_is_discarded():
    cands = [{"id": "Q01", "category": "conceptual", "question": "What does the taxonomy paper claim?", "targets": []},
             {"id": "Q02", "category": "conceptual", "question": "Fine?", "targets": []}]
    raw = [_g("Q01", revised="What decides a category boundary?", issues=["vague referent"]), _g("Q02")]
    seen = []

    def batch_fn(b):
        seen.extend((q["id"], q["question"], q["source_referents"]) for q in b)
        return [_g(q["id"], ans="new for: " + q["question"]) for q in b]

    dropped: list = []
    out = B.regold_revised(raw, cands, batch_fn, dropped)
    assert seen == [("Q01", "What decides a category boundary?", [])]            # only the rewritten one, new wording
    assert out[0]["reference_answer"] == "new for: What decides a category boundary?"   # old gold not reused
    assert out[0]["question_review"]["revised_question"] == "What decides a category boundary?"
    assert out[1] is raw[1] and not dropped


def test_rewrite_that_fails_the_review_again_is_dropped():
    cands = [{"id": "Q01", "category": "conceptual", "question": "Old?", "targets": []}]
    raw = [_g("Q01", revised="Still leaky?")]
    dropped: list = []
    assert B.regold_revised(raw, cands, lambda b: [_g("Q01", revised="Another?", issues=["no_leak"])], dropped) == []
    assert dropped and dropped[0]["question"] == "Q01"
    dropped = []
    assert B.regold_revised(raw, cands, lambda b: [], dropped) == [] and dropped


def test_rewrite_that_states_the_golds_content_is_dropped():
    orig = "How well does a rule that treats nested and independent readings as separate cases apply to mixed queries?"
    leaky = ("How well does the two-case rule (nested readings go to the finer category; independent readings "
             "may belong to several categories) apply to mixed queries?")
    gold = {"reference_answer": "Nested readings go to the finer category, and independent readings may belong to "
                                "several categories, so mixed queries fit badly."}
    assert B.rewrite_leak(orig, leaky, [gold])
    assert not B.rewrite_leak(orig, "How well does the rule for separate cases apply to mixed queries?", [gold])
    cands = [{"id": "Q01", "category": "conceptual", "question": orig, "targets": []}]
    dropped: list = []
    assert B.regold_revised([_g("Q01", revised=leaky, ans=gold["reference_answer"])], cands,
                            lambda b: [_g("Q01", ans="x")], dropped) == []
    assert "states what the gold answers" in dropped[0]["why"][0]


Q10 = ("How far can agreement rates between ambiguous-intent taxonomies be generalised when the comparison uses a "
       "single annotator group and a limited query set?")                                  # real v3 question
Q15 = ("Does an overlap rule for ambiguous search intents that places independent readings in several categories and "
       "nested readings in the finer one hold up when queries have mixed readings, and what does this imply for how "
       "boundary rules should be revised?")                                               # real v3 question


def _leak_gold(qid, ans="x"):
    return {**_g(qid, ans=ans), "required_propositions": [{"id": "AP1", "meaning": "m", "evidence_sets": [["PaperA:P001"]]}]}


SPANS = {"PaperA": {"P001": {"text": "The agreement rates rest on a single annotator group and a limited query set."}}}


def test_question_leak_flags_a_question_that_states_its_evidence_and_misses_a_paraphrase():
    assert B.question_leak(Q10, [_leak_gold("Q10")], SPANS)
    assert not B.question_leak('Does "a single annotator group and a limited query set" matter?', [_leak_gold("Q10")], SPANS)
    assert not B.question_leak(Q15, [_leak_gold("Q15")], SPANS)       # known miss: a paraphrased leak is not caught


def test_leaking_question_gets_one_rewrite_then_is_dropped_if_it_still_leaks():
    cands = [{"id": "Q10", "category": "scope_limitations", "question": Q10, "targets": []}]
    raw = [_leak_gold("Q10")]
    seen = []

    def batch_fn(b):
        seen.extend(q["source_referents"] for q in b)
        return [_g("Q10", revised="How far can agreement rates between taxonomies be generalised?")]

    dropped: list = []
    out = B._rewrite_leaking(raw, cands, batch_fn, SPANS, dropped)
    assert seen and seen[0] and out[0]["question_review"]["revised_question"] and not dropped
    out = B._rewrite_leaking(raw, cands, lambda b: [], SPANS, dropped)
    assert out == [] and "copies its own answer" in dropped[0]["why"][0]
    assert B.regold_revised([_g("Q10", revised=Q10)], cands, lambda b: [_leak_gold("Q10")], dropped := [], SPANS) == []
    assert "still copies the answer" in dropped[0]["why"][0]


def test_public_check_ignores_ordinary_terms_that_look_like_ids(tmp_path):
    pub = tmp_path / "public"
    (pub / "papers").mkdir(parents=True)
    (pub / "papers" / "paper_a.md").write_text("# A\n")
    gold = [{"question_id": "Q01", "reference_answer": "x", "occurrences": ["PaperA:K03"],
             "required_propositions": [{"id": "AP1", "meaning": "m", "evidence_sets": [["E001"]]}]}]
    ok = "Does the V1 response, the P300 wave, additive E171 or the K12 curriculum change with age?"
    (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": ok}]))
    assert V.check_public(pub, gold) == []
    for leak in ("What does E001 say?", "What is in K03?", "Does PaperA say so?"):
        (pub / "questions.json").write_text(json.dumps([{"id": "Q01", "question": leak}]))
        assert V.check_public(pub, gold), leak


def test_paper_id_guard_skips_ids_that_are_words_of_the_study_text():
    from paperfactory.kgbench import papers as PP
    study = {"papers": [{"id": "PaperA", "role": "r", "contribution": "c", "method": "m"}], "links": [],
             "entities": [{"id": "N1", "name": "Visual area V1", "description": "cortex"}],
             "propositions": [], "measurements": [{"id": "V1", "value": 1, "condition": "x"}], "designs": [], "derived": []}
    assert "V1" not in PP._printable_ids(study) and "N1" in PP._printable_ids(study)
