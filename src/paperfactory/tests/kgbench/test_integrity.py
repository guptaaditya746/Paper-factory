"""Stage 3 on the recorded pilot papers (fixtures/pilot_b_taxonomy): one check per paper, one local repair, one
recheck of the changed paragraphs. Haiku is mocked; every call is recorded."""
import json
import re
from pathlib import Path

import pytest

from paperfactory.kgbench import integrity as I  # noqa: E741
from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import Config, StageError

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
    assert I.counts(out["report"]) == {"issues_found": 0, "issues_resolved": 0, "issues_by_kind": {},
                                       "papers_repaired": 0, "recheck_issues": 0, "recheck_on_unchanged_text": 0}
    assert (tmp_path / "c" / "private" / "integrity.json").exists()


def make_ask(pid, kind="invented_finding", recheck=lambda p: {"issues": []}, rewrite=None):
    """Reports one issue on a sentence of `pid` in the first check; the paragraph repair drops that sentence."""
    sid, text, bid = middle_sentence(pid)
    calls = {"n": 0}

    def check(p):
        if doc_of(p, "check") != pid:
            return {"issues": []}
        calls["n"] += 1
        if "\nScope: only the passages with ids" in p:
            return recheck(p)
        return {"issues": [{"kind": kind, "passages": [sid], "promised": None, "detail": "a subgroup result"}]}

    def repair(p):
        blocks = json.JSONDecoder().raw_decode(p.split("\nBlocks:\n")[1])[0]
        assert [b["id"] for b in blocks] == [bid] and "invented_finding: a subgroup result" in blocks[0]["problems"][0]
        return {"blocks": [{"id": bid, "text": rewrite or blocks[0]["text"].replace(text, "").replace("  ", " ").strip()}]}
    return Router(check=check, paragraphs=repair), text, bid


def test_one_issue_is_repaired_locally_rechecked_and_recorded(tmp_path):
    ask, text, _ = make_ask("PaperB")
    out, _ = run(tmp_path, ask)
    assert text not in out["papers"]["PaperB"] and out["papers"]["PaperA"] == DATA["papers"]["PaperA"]
    assert (ask.n("check"), ask.n("paragraphs")) == (4, 1)               # 3 checks + 1 recheck of PaperB, one repair
    rec = out["report"]["PaperB"]
    assert rec["issues"][0]["resolved"] is True and rec["remaining"] == [] and rec["repair"]["changed_blocks"]
    assert I.counts(out["report"])["issues_resolved"] == 1


NEW_SENTENCE = "A further subgroup showed the same pattern in the second cohort."


def swap_in_a_new_claim(ask, text):
    """Make the mocked repair replace the flagged sentence by another new claim (instead of deleting it)."""
    def repair(p):
        b = json.JSONDecoder().raw_decode(p.split("\nBlocks:\n")[1])[0][0]
        return {"blocks": [{"id": b["id"], "text": b["text"].replace(text, NEW_SENTENCE)}]}
    ask.h["paragraphs"] = repair


def flag(where):
    """A recheck reply that reports the first id-carrying passage for which `where(sentence text)` holds."""
    def recheck(p):
        body = p.split("Paper:\n<<<\n")[1]
        sid = next(m.group(1) for m in re.finditer(r"\[(P\d+)\] ([^\[]+)", body) if where(m.group(2)))
        return {"issues": [{"kind": "invented_finding", "passages": [sid], "promised": None, "detail": "still there"}]}
    return recheck


def test_an_issue_the_recheck_finds_in_the_repaired_text_stops_the_run(tmp_path):
    ask, text, _ = make_ask("PaperB", recheck=flag(lambda t: "second cohort" in t))
    swap_in_a_new_claim(ask, text)
    with pytest.raises(StageError, match="after the one repair") as e:
        run(tmp_path, ask)
    assert e.value.details["remaining"]["PaperB"] and ask.n("paragraphs") == 1          # not repaired a second time
    saved = json.loads((tmp_path / "c" / "private" / "integrity.json").read_text())
    assert saved["PaperB"]["issues"][0]["resolved"] is False and saved["PaperB"]["recheck_issues"]
    assert saved["PaperB"]["recheck_unchanged"] == []


def test_a_recheck_issue_on_a_sentence_the_repair_did_not_touch_is_recorded_and_does_not_stop_the_run(tmp_path):
    """Recorded in richness_practice_003 (PaperA): the repair changed one clause of a paragraph, and the recheck then
    reported another sentence of that paragraph, word for word as the complete check had already read it."""
    ask, text, _ = make_ask("PaperB", recheck=flag(lambda t: "second cohort" not in t))
    swap_in_a_new_claim(ask, text)
    out, _ = run(tmp_path, ask)
    rec = out["report"]["PaperB"]
    assert rec["issues"][0]["resolved"] is True and rec["remaining"] == [] and rec["recheck_issues"] == []
    assert len(rec["recheck_unchanged"]) == 1 and rec["recheck_unchanged"][0]["detail"] == "still there"
    c = I.counts(out["report"])
    assert c["recheck_issues"] == 0 and c["recheck_on_unchanged_text"] == 1 and c["issues_resolved"] == 1
    assert NEW_SENTENCE in out["papers"]["PaperB"]


def test_a_repair_that_changes_nothing_leaves_the_issue_open(tmp_path):
    ask, _, _ = make_ask("PaperA")

    def same(p):
        b = json.JSONDecoder().raw_decode(p.split("\nBlocks:\n")[1])[0][0]
        return {"blocks": [{"id": b["id"], "text": b["text"]}]}
    ask.h["paragraphs"] = same
    with pytest.raises(StageError):
        run(tmp_path, ask)
    saved = json.loads((tmp_path / "c" / "private" / "integrity.json").read_text())["PaperA"]
    assert saved["repair"]["changed_blocks"] == [] and saved["issues"][0]["resolved"] is False


def test_a_repair_that_breaks_a_python_check_is_rejected_not_accepted(tmp_path):
    ask, text, bid = make_ask("PaperA", rewrite="The method uses K01 and PaperA throughout, see doi 10.1000/x.")
    with pytest.raises(StageError):
        run(tmp_path, ask)
    saved = json.loads((tmp_path / "c" / "private" / "integrity.json").read_text())["PaperA"]
    assert saved["repair"]["rejected_edits"] and saved["repair"]["changed_blocks"] == []


def test_invalid_passage_ids_are_retried_and_unusable_items_are_counted(tmp_path):
    sid, _, _ = middle_sentence("PaperA")
    replies = iter([{"issues": [{"kind": "contradiction", "passages": ["P999"], "promised": None, "detail": "d"}]},
                    {"issues": [{"kind": "nonsense", "passages": [sid], "promised": None, "detail": "d"}]},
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


def test_a_contradiction_between_two_paragraphs_is_resolved_by_editing_one(tmp_path):
    """Recorded in simplified_legal_001 (PaperC): the repair edited one of the two flagged paragraphs; the recheck found nothing."""
    md = DATA["papers"]["PaperA"]
    ps = P.passages(md)
    bl = {b["id"]: b for b in P.blocks(md)}
    two = [x for x in ps if bl[x["block"]]["kind"] == "text" and len(x["text"]) > 80][5::7][:2]
    assert two[0]["block"] != two[1]["block"]
    issue = {"issues": [{"kind": "contradiction", "passages": [x["id"] for x in two], "promised": None, "detail": "they differ"}]}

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
