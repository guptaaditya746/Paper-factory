"""Stage 3 on the recorded pilot papers (fixtures/pilot_b_taxonomy): one check per paper, then bounded repairs by
severity (paragraph repair and recheck, sentence-level correction and recheck). Haiku is mocked; every call is recorded."""
import json
import re
from pathlib import Path


from paperfactory.kgbench import integrity as I  # noqa: E741
from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import Config

from .study_fixtures import Router

FIX = Path(__file__).parent / "fixtures" / "pilot_b_taxonomy"
DATA = {k: json.loads((FIX / f"{k}.json").read_text()) for k in ("study", "briefs", "papers")}


def doc_of(prompt: str, which: str) -> str:
    """The original paper whose numbered text is in the prompt."""
    body = prompt.split("Paper:\n<<<\n", 1)[1]
    return next(pid for pid, md in DATA["papers"].items() if body.startswith(md.splitlines()[0]))


def middle_sentence(pid: str):
    """(passage id, text, block id) of a sentence in a plain paragraph of the paper."""
    md = DATA["papers"][pid]
    ps = P.passages(md)
    bl = {b["id"]: b for b in P.blocks(md)}
    x = next(x for x in ps[len(ps) // 2:] if bl[x["block"]]["kind"] == "text" and len(x["text"]) > 80)
    return x["id"], x["text"], x["block"]


def run(tmp_path, ask, **kw):
    cfg = Config(out=tmp_path / "c", ask=ask, workers=1, retries=1, **kw)
    return I.check_integrity(DATA["papers"], DATA["study"], DATA["briefs"], cfg), cfg


def clean(p):
    return {"issues": []}


def test_the_recorded_papers_pass_the_python_checks():
    for pid, md in DATA["papers"].items():
        assert P.check_paper(md, DATA["briefs"][pid], DATA["study"]) == [], pid


def test_clean_papers_cost_one_call_each_and_are_unchanged(tmp_path):
    ask = Router(check=clean)
    out, _ = run(tmp_path, ask)
    assert out["papers"] == DATA["papers"] and ask.n("check") == 3 and ask.n("paragraphs") == 0
    assert I.counts(out["report"]) == {"issues_found": 0, "issues_resolved": 0, "issues_by_kind": {}, "papers_repaired": 0,
                                       "recheck_issues": 0, "recheck_on_unchanged_text": 0, "sentences_corrected": 0,
                                       "minor_accepted": 0, "material_unresolved": 0}
    assert (tmp_path / "c" / "private" / "integrity.json").exists() and I.unresolved(out["report"]) == {}


NEW_SENTENCE = "A further subgroup showed the same pattern in the second cohort."
HEDGED = "A further subgroup may show the same pattern, a hypothesis not tested here."


def blocks_of(p):
    return json.JSONDecoder().raw_decode(p.split("\nBlocks:\n")[1])[0]


def is_sentence_call(p) -> bool:
    """The sentence-level correction uses the paragraph-repair prompt with passage ids (P012) as block ids."""
    return all(b["id"].startswith("P") for b in blocks_of(p))


def make_ask(pid, kind="invented_finding", severity="material", recheck=lambda p: {"issues": []}, rewrite=None,
             sentence=None):
    """Reports one issue on a sentence of `pid` in the first check. The paragraph repair drops that sentence (or
    writes `rewrite`); `sentence(blocks)` answers the sentence-level correction (default: fails the test if called)."""
    sid, text, bid = middle_sentence(pid)

    def check(p):
        if doc_of(p, "check") != pid:
            return {"issues": []}
        if "\nScope: only the passages with ids" in p:
            return recheck(p)
        return {"issues": [{"kind": kind, "severity": severity, "passages": [sid], "promised": None, "detail": "a subgroup result"}]}

    def repair(p):
        blocks = blocks_of(p)
        if is_sentence_call(p):
            assert sentence is not None, "no sentence-level correction expected"
            return {"blocks": sentence(blocks)}
        assert [b["id"] for b in blocks] == [bid] and "invented_finding: a subgroup result" in blocks[0]["problems"][0]
        return {"blocks": [{"id": bid, "text": rewrite(blocks[0]["text"]) if callable(rewrite) else rewrite
                            or blocks[0]["text"].replace(text, "").replace("  ", " ").strip()}]}
    return Router(check=check, paragraphs=repair), text, bid


def flag(where, severity="material", times=1):
    """Recheck replies: report the first id-carrying passage for which `where(sentence text)` holds, for the first
    `times` recheck calls; clean afterwards."""
    left = {"n": times}

    def recheck(p):
        if left["n"] <= 0:
            return {"issues": []}
        left["n"] -= 1
        body = p.split("Paper:\n<<<\n")[1]
        sid = next(m.group(1) for m in re.finditer(r"\[(P\d+)\] ([^\[]+)", body) if where(m.group(2)))
        return {"issues": [{"kind": "invented_finding", "severity": severity, "passages": [sid], "promised": None, "detail": "still there"}]}
    return recheck


def n_sentence_calls(ask) -> int:
    return sum(1 for name, _ in ask.calls if name == "paragraphs") - 1


def test_one_issue_is_repaired_locally_rechecked_and_recorded(tmp_path):
    ask, text, _ = make_ask("PaperB")
    out, _ = run(tmp_path, ask)
    assert text not in out["papers"]["PaperB"] and out["papers"]["PaperA"] == DATA["papers"]["PaperA"]
    assert (ask.n("check"), ask.n("paragraphs")) == (4, 1)               # 3 checks + 1 recheck of PaperB, one repair
    rec = out["report"]["PaperB"]
    assert rec["issues"][0] | {"severity": "material", "origin": "pre_existing", "resolved": True} == rec["issues"][0]
    assert rec["remaining"] == [] and rec["repair"]["changed_blocks"] and rec["correction"] is None
    assert I.counts(out["report"])["issues_resolved"] == 1


def test_a_minor_issue_is_recorded_and_nothing_is_repaired(tmp_path):
    ask, text, _ = make_ask("PaperB", severity="minor")
    out, _ = run(tmp_path, ask)
    rec = out["report"]["PaperB"]
    assert out["papers"] == DATA["papers"] and ask.n("paragraphs") == 0 and ask.n("check") == 3
    assert rec["minor"] == ["PaperB.i1"] and rec["remaining"] == [] and rec["repair"] is None
    c = I.counts(out["report"])
    assert (c["minor_accepted"], c["material_unresolved"], c["issues_found"]) == (1, 0, 1)


def test_a_material_defect_the_repair_introduced_gets_one_sentence_level_correction(tmp_path):
    """The paragraph repair swaps the flagged sentence for a new claim; the recheck reports it (introduced_by_repair);
    exactly that sentence is corrected and rechecked; the rest of the repaired paragraph is kept."""
    ask, text, bid = make_ask("PaperB", rewrite=lambda t: t.replace(middle_sentence("PaperB")[1], NEW_SENTENCE),
                              recheck=flag(lambda t: "second cohort" in t),
                              sentence=lambda bs: [{"id": b["id"], "text": HEDGED} for b in bs])
    out, _ = run(tmp_path, ask)
    rec, doc = out["report"]["PaperB"], out["papers"]["PaperB"]
    assert HEDGED in doc and NEW_SENTENCE not in doc and text not in doc
    assert rec["recheck_issues"][0] | {"origin": "introduced_by_repair", "severity": "material", "resolved": True} == rec["recheck_issues"][0]
    assert rec["issues"][0]["resolved"] is True and rec["remaining"] == []
    cor = rec["correction"]
    assert len(cor["changed"]) == 1 and cor["sentences"][cor["changed"][0]] == {"before": NEW_SENTENCE, "after": HEDGED}
    assert n_sentence_calls(ask) == 1 and ask.n("check") == 5            # 3 checks, recheck, recheck of the one sentence
    assert I.counts(out["report"])["sentences_corrected"] == 1


def test_a_material_defect_found_later_in_untouched_text_is_corrected_too_and_the_first_repair_is_kept(tmp_path):
    """Recorded in richness_practice_003 (PaperA) and simplified_legal_003 (PaperA): the recheck reports a sentence of
    the repaired paragraph that the repair had not touched. Material: corrected at sentence level (origin pre_existing),
    not waved through and not a reason to stop."""
    ask, text, _ = make_ask("PaperB", rewrite=lambda t: t.replace(middle_sentence("PaperB")[1], NEW_SENTENCE),
                            recheck=flag(lambda t: "second cohort" not in t),
                            sentence=lambda bs: [{"id": b["id"], "text": HEDGED} for b in bs])
    out, _ = run(tmp_path, ask)
    rec, doc = out["report"]["PaperB"], out["papers"]["PaperB"]
    assert rec["recheck_issues"][0]["origin"] == "pre_existing" and rec["recheck_issues"][0]["resolved"] is True
    assert NEW_SENTENCE in doc and HEDGED in doc and rec["remaining"] == []          # both repairs are in the text
    assert I.counts(out["report"])["recheck_on_unchanged_text"] == 1 and n_sentence_calls(ask) == 1


def test_a_minor_recheck_issue_is_accepted_without_a_correction(tmp_path):
    ask, _, _ = make_ask("PaperB", recheck=flag(lambda t: True, severity="minor"))
    out, _ = run(tmp_path, ask)
    rec = out["report"]["PaperB"]
    assert rec["minor"] == ["PaperB.r1"] and rec["remaining"] == [] and rec["correction"] is None
    assert rec["issues"][0]["resolved"] is True and n_sentence_calls(ask) == 0


def test_a_material_defect_left_after_the_sentence_correction_is_listed_and_does_not_raise(tmp_path):
    ask, text, _ = make_ask("PaperB", rewrite=lambda t: t.replace(middle_sentence("PaperB")[1], NEW_SENTENCE),
                            recheck=flag(lambda t: "second cohort" in t or "hypothesis not tested" in t, times=2),
                            sentence=lambda bs: [{"id": b["id"], "text": HEDGED} for b in bs])
    out, _ = run(tmp_path, ask)                                           # no StageError: the collection goes on
    rec = out["report"]["PaperB"]
    assert rec["remaining"] == ["PaperB.c1"]                               # one defect, listed once, at its last form
    assert rec["issues"][0]["superseded_by"] == ["PaperB.r1"] and rec["recheck_issues"][0]["superseded_by"] == ["PaperB.c1"]
    assert rec["recheck_issues"][0]["resolved"] is False and I.unresolved(out["report"]) == {"PaperB": ["PaperB.c1"]}
    assert n_sentence_calls(ask) == 1 and ask.n("check") == 5            # bounded: nothing is repaired a third time
    assert HEDGED in out["papers"]["PaperB"] and out["papers"]["PaperA"] == DATA["papers"]["PaperA"]
    assert I.counts(out["report"])["material_unresolved"] == 1


def test_a_paragraph_repair_that_changes_nothing_sends_the_sentence_to_the_correction(tmp_path):
    seen = {}

    def one(bs):
        seen["blocks"] = bs
        return [{"id": bs[0]["id"], "text": ""}]                         # no honest version: the sentence is removed
    ask, text, _ = make_ask("PaperA", rewrite=lambda t: t, sentence=one)
    out, _ = run(tmp_path, ask)
    rec = out["report"]["PaperA"]
    assert rec["repair"]["changed_blocks"] == [] and seen["blocks"][0]["text"] == text and len(seen["blocks"]) == 1
    assert text not in out["papers"]["PaperA"] and rec["issues"][0]["resolved"] is True and rec["remaining"] == []
    assert rec["correction"]["sentences"][rec["correction"]["changed"][0]]["after"] == "" and ask.n("check") == 3


def test_edits_that_break_a_python_check_or_change_nothing_are_rejected_and_the_issue_stays_listed(tmp_path):
    bad = "The method uses K01 and PaperA throughout, see doi 10.1000/x."
    ask, text, bid = make_ask("PaperA", rewrite=bad, sentence=lambda bs: [{"id": bs[0]["id"], "text": bs[0]["text"]}])
    out, _ = run(tmp_path, ask)
    rec = out["report"]["PaperA"]
    assert rec["repair"]["rejected_edits"] and rec["repair"]["changed_blocks"] == []
    assert rec["correction"]["rejected_edits"][0]["fails"] == ["the sentence came back unchanged"]
    assert rec["remaining"] == ["PaperA.i1"] and out["papers"]["PaperA"] == DATA["papers"]["PaperA"]


def test_correct_recorded_fixes_a_released_sentence_and_reports_where_it_moved(tmp_path):
    """The path used for simplified_legal_003: an issue recorded under the rule before severities (`recheck_unchanged`,
    no severity) is corrected in place; only that sentence changes."""
    sid, text, bid = middle_sentence("PaperB")
    old_rec = {"issues": [], "repair": None, "recheck_issues": [], "unusable_items": 0, "python": [], "remaining": [],
               "recheck_unchanged": [{"kind": "invented_finding", "passages": [sid], "promised": None, "detail": "a guess as fact"}]}
    ask = Router(check=lambda p: {"issues": []}, paragraphs=lambda p: {"blocks": [{"id": sid, "text": HEDGED}]})
    cfg = Config(out=tmp_path / "c", ask=ask, workers=1, retries=1)
    doc = DATA["papers"]["PaperB"]
    new, rec, moved = I.correct_recorded("PaperB", DATA["papers"], DATA["study"], DATA["briefs"]["PaperB"], old_rec, [sid], cfg)
    x = next(x for x in P.passages(doc) if x["id"] == sid)
    (a, b), = moved.values()
    assert list(moved) == [(x["start"], x["end"])] and new[a:b] == HEDGED
    assert new == doc[:x["start"]] + HEDGED + doc[x["end"]:]                 # nothing else changed
    assert rec["remaining"] == [] and rec["recheck_issues"][0]["resolved"] is True and "recheck_unchanged" not in rec
    assert rec["recheck_issues"][0] | {"severity": "material", "origin": "pre_existing"} == rec["recheck_issues"][0]
    assert (ask.n("paragraphs"), ask.n("check")) == (1, 1) and old_rec["recheck_unchanged"][0].get("severity") is None


def test_invalid_passage_ids_are_retried_and_unusable_items_are_counted(tmp_path):
    sid, _, _ = middle_sentence("PaperA")
    replies = iter([{"issues": [{"kind": "contradiction", "severity": "material", "passages": ["P999"], "promised": None, "detail": "d"}]},
                    {"issues": [{"kind": "nonsense", "severity": "material", "passages": [sid], "promised": None, "detail": "d"}]},
                    {"issues": []}])
    ask = Router(check=lambda p: next(replies) if doc_of(p, "check") == "PaperA" else {"issues": []})
    out, _ = run(tmp_path, ask)
    assert out["report"]["PaperA"]["issues"] == [] and out["report"]["PaperA"]["unusable_items"] == 1
    assert ask.n("check") == 4                                  # two bad replies for PaperA (retries=1), one each for B, C


def test_missing_contribution_needs_a_promised_id_and_goes_to_the_best_paragraph(tmp_path):
    study = json.loads(json.dumps(DATA["study"]))
    study["papers"][0]["promised"] = [{"id": "PaperA.C1", "what": "a category scheme with boundary cases", "delivered_by": ["K01"]}]
    view = I.world_view(study, "PaperA", {})
    assert view["promised"] == [{"id": "C1", "what": "a category scheme with boundary cases", "delivered_by": ["K01"]}]
    doc = DATA["papers"]["PaperA"]
    issues = [{"kind": "missing_contribution", "passages": [], "promised": "C1", "detail": "never stated", "blocks": []}]
    tg = I._targets(doc, issues, view)
    assert len(tg) == 1 and issues[0]["target_blocks"] == list(tg)
    assert next(b for b in P.blocks(doc) if b["id"] in tg)["kind"] == "text"


def test_attributed_claims_are_checked_against_the_cited_papers_own_text():
    view = I.world_view(DATA["study"], "PaperB", DATA["papers"])
    assert view["cited_claims"] and all(c["cited_passages"] for c in view["cited_claims"])
    assert {c["fidelity"] for c in view["cited_claims"]} <= {"accurate", "overstated", "inaccurate"}
    assert all("promised" not in s for s in view["statements"]) and not any(s["type"] == "AttributedClaim" for s in view["statements"])


def test_prompt_has_policy_scope_and_all_kinds():
    from paperfactory.kgbench import llm
    t = llm.prompt("check_paper_integrity")[0]
    assert "{{policy}}" in t and "{{world}}" in t and "{{scope}}" in t and "{{paper}}" in t
    for k in I.KINDS:
        assert f"`{k}`" in t
    assert "NOT defects" in t and "explanations" in t
    assert all(f"`{x}`" in t for x in I.SEVERITIES) and '"severity": "material" | "minor"' in t


def test_a_contradiction_between_two_paragraphs_is_resolved_by_editing_one(tmp_path):
    """Recorded in simplified_legal_001 (PaperC): the repair edited one of the two flagged paragraphs; the recheck found nothing."""
    md = DATA["papers"]["PaperA"]
    ps = P.passages(md)
    bl = {b["id"]: b for b in P.blocks(md)}
    two = [x for x in ps if bl[x["block"]]["kind"] == "text" and len(x["text"]) > 80][5::7][:2]
    assert two[0]["block"] != two[1]["block"]
    issue = {"issues": [{"kind": "contradiction", "severity": "material", "passages": [x["id"] for x in two], "promised": None, "detail": "they differ"}]}

    def check(p):
        if doc_of(p, "check") != "PaperA":
            return {"issues": []}
        return {"issues": []} if "\nScope: only the passages with ids" in p else issue

    def repair(p):
        b = json.JSONDecoder().raw_decode(p.split("\nBlocks:\n")[1])[0]
        assert len(b) == 2
        return {"blocks": [{"id": b[0]["id"], "text": b[0]["text"].replace(two[0]["text"], "").strip() or "Only this remains here."},
                           {"id": b[1]["id"], "text": b[1]["text"]}]}
    out, _ = run(tmp_path, Router(check=check, paragraphs=repair))
    rec = out["report"]["PaperA"]
    assert len(rec["repair"]["changed_blocks"]) == 1 and rec["issues"][0]["resolved"] is True and rec["remaining"] == []


def test_world_view_names_the_tables_and_single_values_as_world_content():
    from paperfactory.tests.kgbench import v2_studies as S
    s = S.experimental()
    s["tables"] = [{"id": "S1", "paper": "PaperA", "design": "X1", "kind": "protocol", "caption": "Field protocol.",
                    "columns": ["Step", "Setting"], "rows": [["Plots", 48], ["Season", "one"]]}]
    view = I.world_view(s, "PaperA", {})
    assert [(t["table"], t["kind"]) for t in view["tables"]] == [("Table 1", "protocol"), ("Table 2", "results"),
                                                                   ("Table 3", "results"), ("Table 4", "results")]
    assert view["values"] == []
    assert {"name": "Drip irrigation", "kind": "method", "description": "Water delivered at the root zone through tubes."} in view["entities"]
    assert view["entities"] == P.build_brief(s, "PaperA", {})["entities"]        # the checker sees what the writer saw
    from paperfactory.kgbench import llm
    assert "printed by code from the world" in llm.prompt("check_paper_integrity")[0]


def test_the_paragraph_repair_is_given_design_and_entity_descriptions():
    from paperfactory.tests.kgbench import v2_studies as S
    s = S.experimental()
    k = I._knowledge(I.world_view(s, "PaperA", {}), P.build_brief(s, "PaperA", {}))
    assert {"described": "Site Alpha (site): A clay-soil field."} in k
    assert any(x.get("described", "").startswith("field experiment: Paired plots") for x in k)
