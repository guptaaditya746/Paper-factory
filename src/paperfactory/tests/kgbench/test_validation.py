"""validation.py with a mocked Haiku: routing by prompt text, exact prompt inputs, rejection and queue rules."""
import re

import pytest

from paperfactory.kgbench import benchmark as B
from paperfactory.kgbench import validation as V
from paperfactory.kgbench.llm import Config, fill, prompt

from .bench_fixtures import CONC_LEDGER, CONC_PAPERS, EXP_LEDGER, EXP_PAPERS, reply

@pytest.fixture(autouse=True)
def _no_gold_repair(monkeypatch):
    """The one gold repair is a model call of its own (tested in test_gold_semantics); here it finds nothing."""
    monkeypatch.setattr(V, "repair_gold_qf", lambda *a, **k: (None, ["repair not available in this test"]))


Q = {"id": "Q01", "category": "synthesis", "targets": ["PaperA:K02", "PaperB:K11"],
     "question": "How do the two trials differ in what they found about biochar and maturity time?"}
G = {"question_id": "Q01", "category": "synthesis", "reference_answer": "GOLD-ANSWER-TEXT biochar shortens maturity.",
     "verdict": None, "qualifications": ["one feedstock per trial"], "unjustified_conclusions": [],
     "required_propositions": [{"id": "AP1", "meaning": "Biochar piles matured nine days sooner.", "evidence_sets": [["E002"]]},
                               {"id": "AP2", "meaning": "On residue biochar piles matured in 20 days.", "evidence_sets": [["E004"]]}],
     "occurrences": Q["targets"], "min_papers": 2, "papers_options": [["PaperA", "PaperB"]]}


class Mock:
    """Routes by task line. `blind` is a list of answers returned in order; `cover` maps a marker to coverage."""

    def __init__(self, blind=("A1",), cover=None, judge=None, closed="CLOSED", contradict=()):
        self.prompts, self.blind, self.cover, self.judge, self.closed = [], list(blind), cover or {}, judge or {}, closed
        self.contradict = set(contradict)

    def next_blind(self):
        return self.blind.pop(0) if len(self.blind) > 1 else self.blind[0]

    def __call__(self, p):
        self.prompts.append(p)
        if "answer each question using only the papers" in p:
            qs = json_part(p, "QUESTIONS")
            return reply({"answers": [{"id": q["id"], "answer": self.next_blind(), "quotes": [{"paper": "PaperA", "quote": "Piles with added biochar reached maturity nine days sooner"}], "verdict": None} for q in qs]})
        if "compare an answer with a list" in p:
            out = []
            for it in json_part(p, "ITEMS"):
                ans = it["answer"]["answer"]
                cov = self.cover.get(ans, "yes")
                out.append({"id": it["id"], "coverage": [{"id": r["id"], "covered": cov} for r in it["gold"]["required_propositions"]],
                            "verdict_agreement": "not_applicable", "contradicts_gold": ans in self.contradict})
            return reply({"results": out})
        if "judge whether a gold answer" in p:
            return reply({"results": [{"id": it["id"], "unambiguous": True, "gold_supported_by_passages": True,
                                       "qualifications_needed_kept": True, "minimal": True, "not_needed": [], "note": "ok"} | self.judge
                                      for it in json_part(p, "ITEMS")]})
        if "from general knowledge" in p:
            ids = re.findall(r'"id": "(Q\d+)"', p)
            return reply({"answers": [{"id": i, "answer": self.closed, "verdict": None} for i in ids]})
        raise AssertionError("unrouted prompt: " + p[:80])


def json_part(p, name):
    import json
    body = p.split(f"\n{name}\n", 1)[1]
    return json.JSONDecoder().raw_decode(body.lstrip())[0]


def run(tmp_path, mock, cands=None, gold=None, papers=EXP_PAPERS, ledger=EXP_LEDGER):
    cfg = Config(out=tmp_path, ask=mock, workers=1, retries=1)
    return V.validate_benchmark(papers, cands or [Q], gold or [G], ledger, cfg)


def test_kept_when_blind_agrees(tmp_path):
    out = run(tmp_path, Mock())
    q = out["questions"][0]
    assert q["status"] == "kept" and q["reasons"] == [] and out["review_queue"] == []
    assert out["report"]["counts"] == {"candidates": 1, "kept": 1, "rejected": 0, "needs_review": 0,
                                           "queued": 0}
    assert out["report"]["per_question"]["Q01"]["blind"]["quotes"][0]["found"] is True
    assert [x["id"] for x in V.public_questions(out["questions"])] == ["Q01"]
    assert set(V.public_questions(out["questions"])[0]) == {"id", "question"}


def test_blind_prompts_have_exact_inputs_and_no_gold(tmp_path):
    m = Mock(blind=("wrong",), cover={"wrong": "no"})
    run(tmp_path, m)
    blinds = [p for p in m.prompts if "answer each question using only the papers" in p]
    pb = B.papers_block(EXP_PAPERS)
    assert blinds[0] == fill(prompt("blind_answer")[0], papers=pb, questions=[{"id": Q["id"], "question": Q["question"]}])
    for p in blinds:
        for secret in ("GOLD-ANSWER-TEXT", "Biochar piles matured nine days sooner.", "AP1", "E002", "min_papers",
                       "PLANNED-SECRET", "synthesis", "papers_options"):
            assert secret not in p
    # the document-subset check (a second blind call) sees one paper only, and still no gold
    heads = lambda t: re.findall(r"^=== (Paper[AB]) ===$", t, re.M)  # noqa: E731
    assert heads(blinds[0]) == ["PaperA", "PaperB"] and len(blinds) == 2 and len(heads(blinds[1])) == 1


def test_blind_omission_is_a_diagnostic_not_a_veto(tmp_path):
    m = Mock(blind=("wrong1",), cover={"wrong1": "no"})
    out = run(tmp_path, m)
    q = out["questions"][0]
    assert q["status"] == "kept" and q["reasons"] == [] and "blind_incomplete" in q["flags"]
    assert not any("fresh, careful re-read" in p for p in m.prompts)          # no second full-corpus blind answer
    assert len([p for p in m.prompts if "answer each question using only the papers" in p and p.count("=== Paper") == 2]) == 1


def test_blind_contradiction_after_the_failed_repair_is_queued_not_released(tmp_path):
    out = run(tmp_path, Mock(blind=("wrong1",), cover={"wrong1": "no"}, contradict=("wrong1",)))
    q = out["questions"][0]
    assert q["status"] != "kept" and q["reasons"][0].startswith("blind_contradicts_gold")
    assert len(out["review_queue"]) == 1 and V.public_questions(out["questions"]) == []


def test_closed_book_full_match_flags_but_keeps(tmp_path):
    m = Mock(closed="CLOSED-GUESS", cover={})
    out = run(tmp_path, m)
    q = out["questions"][0]
    assert q["status"] == "kept" and "guessable" in q["flags"]
    # closed-book prompt: no papers, asks for a guess
    cb = next(p for p in m.prompts if "from general knowledge" in p)
    assert "PaperA" not in cb and "turning" not in cb.lower().split("questions")[0]
    out = run(tmp_path / "b", Mock(closed="partial-guess", cover={"partial-guess": "no"}))
    assert "guessable" not in out["questions"][0]["flags"]


def test_unsupported_or_ambiguous_gold_rejected(tmp_path):
    out = run(tmp_path, Mock(judge={"gold_supported_by_passages": False, "note": "beyond passages"}))
    q = out["questions"][0]
    assert q["status"] == "needs_review" and q["reasons"][0].startswith("gold_unsupported")      # the one repair found nothing
    out = run(tmp_path / "b", Mock(judge={"unambiguous": False}))
    assert out["questions"][0]["reasons"][0].startswith("gold_ambiguous")
    out = run(tmp_path / "c", Mock(judge={"qualifications_needed_kept": False}))
    q = out["questions"][0]          # a missing caveat the answer cannot do without: the gold goes to the review queue
    assert q["status"] == "needs_review" and "qualifications_incomplete" in q["flags"]
    assert out["review_queue"][0]["question_id"] == "Q01" and q["reasons"][0].startswith("gold_not_releasable")


def test_diagnostic_flags_do_not_block_and_closed_book_coverage_is_only_recorded(tmp_path):
    out = run(tmp_path, Mock(blind=("wrong1",), cover={"wrong1": "no"}))        # closed book answers "yes" to everything
    q = out["questions"][0]
    assert q["status"] == "kept" and {"guessable", "blind_incomplete"} <= set(q["flags"]) and out["review_queue"] == []
    assert not {"guessable", "blind_incomplete", "closed_book_unavailable"} & set(V.BLOCKING_FLAGS)


def test_one_paper_enough_records_min_papers_one(tmp_path):
    out = run(tmp_path, Mock())                           # the single-paper blind answer covers everything
    g = out["gold"][0]
    assert g["min_papers"] == 1 and g["cross_paper"]["needed_to_answer"] == "no"
    assert g["cross_paper"]["min_papers_from_evidence"] == 2
    out = run(tmp_path / "b", Mock(blind=("full", "wrong"), cover={"wrong": "no"}))
    g = out["gold"][0]                                    # the one-paper answer missed a proposition: not shown either way
    assert g["cross_paper"]["needed_to_answer"] in ("yes", "inconclusive")
    assert g["min_papers"] == 2


def test_no_gold_and_invalid_gold_and_duplicates(tmp_path):
    q2 = {**Q, "id": "Q02", "question": Q["question"] + " Please explain."}
    q3 = {"id": "Q03", "category": "scope_limitations", "targets": ["PaperA:K03"], "question": "Which feedstocks were left out?"}
    bad = {**G, "question_id": "Q03", "required_propositions": [{"id": "AP1", "meaning": "m", "evidence_sets": [["E999"]]}],
           "occurrences": q3["targets"]}
    out = run(tmp_path, Mock(blind=("a", "b")), cands=[Q, q2, q3, {**Q, "id": "Q04", "question": "No gold for this one at all?"}],
              gold=[G, {**G, "question_id": "Q02"}, bad])
    st = {x["id"]: x for x in out["questions"]}
    assert st["Q01"]["status"] == "kept"
    assert st["Q02"]["status"] == "rejected" and st["Q02"]["reasons"] == ["duplicate: of Q01"]
    assert st["Q03"]["reasons"][0].startswith("gold_invalid") and "does not exist" in st["Q03"]["reasons"][0]
    assert st["Q04"]["reasons"] == ["no_valid_gold"]
    assert out["report"]["rejected_by_reason"] == {"duplicate": 1, "gold_invalid": 1, "no_valid_gold": 1}
    kept, _ = B.select(out["questions"], out["gold"], 10)
    assert [q["id"] for q in kept] == ["Q01"]


def test_conceptual_collection_validates(tmp_path):
    q = {"id": "Q01", "category": "conceptual", "targets": ["PaperX:K02"],
         "question": "What makes a seed count as animal-dispersed in the scheme?"}
    g = {**G, "question_id": "Q01", "category": "conceptual", "min_papers": 1, "papers_options": [["PaperX"]],
         "required_propositions": [{"id": "AP1", "meaning": "An animal carries or eats it.", "evidence_sets": [["E102"]]}],
         "occurrences": ["PaperX:K02"]}
    out = run(tmp_path, Mock(), cands=[q], gold=[g], papers=CONC_PAPERS, ledger=CONC_LEDGER)
    assert out["questions"][0]["status"] == "kept"


def test_report_md_states_caveat(tmp_path):
    out = run(tmp_path, Mock())
    md = V.report_md(out["report"], out["questions"], out["gold"])
    assert "not proof of validity" in md and "Q01" in md and "1 kept" in md


def test_locate_exact_and_whitespace():
    assert V.locate("a b  c\nd", "b c d") == 2 and V.locate("abc", "x") is None and V.locate("abc", " ") is None


def test_blind_compare_judge_calls_are_batched_and_a_bad_item_is_asked_again_alone(tmp_path):
    qs = [{**Q, "id": f"Q{i:02d}", "question": f"Question number {i} about {w} and the other thing?"}
          for i, w in enumerate(["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf"], 1)]
    gold = [{**G, "question_id": q["id"]} for q in qs]

    class Bad(Mock):
        dropped = False

        def __call__(self, p):
            r = super().__call__(p)
            if "answer each question using only the papers" in p and not self.dropped and "Q03" in p and "Q04" in p:
                self.dropped = True                      # one batched entry comes back without its answer
                import json
                o = json.loads(r)
                o["answers"] = [a for a in o["answers"] if a["id"] != "Q03"]
                return reply(o)
            return r
    m = Bad(blind=("a", "b", "c", "d", "e", "f", "g"))
    out = run(tmp_path, m, cands=qs, gold=gold)
    blind = [p for p in m.prompts if "answer each question using only the papers" in p and p.count("=== Paper") == 3]
    assert len(blind) == 3                                # 7 questions: 5 + 2 in batches, then Q03 alone
    assert sum(1 for p in blind if '"id": "Q03"' in p) == 2 and '"id": "Q04"' not in blind[-1]
    assert len([p for p in m.prompts if "compare an answer with a list" in p]) == 11   # 2 first-pass + 2 closed-book + 7 single-paper checks
    assert len([p for p in m.prompts if "judge whether a gold answer" in p]) == 2
    assert all(r["status"] == "kept" or r["reasons"][0].startswith("duplicate") or r["reasons"][0].startswith("near")
               for r in out["questions"])
