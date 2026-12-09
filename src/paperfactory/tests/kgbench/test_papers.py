"""papers.py: tables, briefs, checks, writing order and repair (mocked LLM, no network)."""
import copy
import json

import pytest

from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import Config
from paperfactory.tests.kgbench import v2_studies as S


@pytest.fixture
def exp():
    return S.experimental()


def rows(md):
    lines = md.splitlines()
    head = [c.strip() for c in lines[0].strip("|").split("|")]
    return head, [[c.strip() for c in ln.strip("|").split("|")] for ln in lines[2:]]


# ---------------------------------------------------------------- tables

def test_filename():
    assert P.filename("PaperA") == "paper_a.md"
    assert P.filename("PaperAB") == "paper_a_b.md"


def test_tables_one_per_design_and_measure_with_caption_and_measure(exp):
    ts = P.render_tables(exp, "PaperA")
    assert [t["id"] for t in ts] == ["T1", "T2", "T3"]
    assert [t["measure"] for t in ts] == ["Yield (t/ha)", "Water use (m3)", "Dominant weed type"]
    assert all(t["design"] == "X1" for t in ts)
    for t in ts:
        assert t["measure"] in t["caption"] and "field experiment" in t["caption"]
    assert P.render_tables(exp, "PaperB") == []


def test_delta_equals_derived_and_sign_is_row_minus_baseline(exp):
    t1, t2, _ = P.render_tables(exp, "PaperA")
    head, body = rows(t1["markdown"])
    assert head[:3] == ["Subject", "Site Alpha", "Site Beta"]
    assert "Δ vs Flood irrigation (Site Alpha)" in head
    base, drip = body
    assert base[0].startswith("Flood irrigation") and drip[0].startswith("Drip irrigation")
    # every delta cell = (row - baseline row) computed from the printed values, and = the derived value
    for col, d in ((1, 1.2), (2, 0.6)):
        printed = float(drip[col]) - float(base[col])
        assert abs(printed - d) < 1e-9 and drip[col + 2] == f"{d:.3f}"
        assert base[col + 2] == "–"
    head2, body2 = rows(t2["markdown"])
    assert head2 == ["Subject", "Value", "Δ vs Flood irrigation"]
    assert body2[1][2] == "-300.000" and float(body2[1][1]) - float(body2[0][1]) == -300


def test_each_value_in_exactly_one_cell_under_its_measure(exp):
    ts = {t["measure"]: t["markdown"] for t in P.render_tables(exp, "PaperA")}
    assert "5.200" in ts["Yield (t/ha)"] and "5.200" not in ts["Water use (m3)"]
    assert "600.000" in ts["Water use (m3)"] and "600.000" not in ts["Yield (t/ha)"]


def test_text_values_printed_as_is_and_no_delta_for_them(exp):
    t3 = P.render_tables(exp, "PaperA")[2]["markdown"]
    assert "grasses" in t3 and "broadleaf" in t3 and "Δ" not in t3


def test_no_delta_without_baseline(exp):
    s = copy.deepcopy(exp)
    s["designs"][0]["baseline"] = None
    s["derived"] = []
    for t in P.render_tables(s, "PaperA"):
        assert "Δ" not in t["markdown"] and "Δ" not in t["caption"]


def test_conceptual_study_has_no_tables():
    assert P.render_tables(S.conceptual(), "PaperC") == []


# ---------------------------------------------------------------- briefs

def test_brief_experimental_relations_designs_cites(exp):
    a = P.build_brief(exp, "PaperA", {"focus": "x"})
    assert a["options"] == {"focus": "x"}
    k = {x["id"]: x for x in a["knowledge"]}
    assert "K12" not in k and set(k) == {"K01", "K02", "K03", "K04", "K05", "K06", "K07"}
    rel = k["K03"]["relations"][0]
    assert rel["rel"] == "supports" and rel["target_statement"] == "Better root oxygenation explains the gain."
    assert rel["target_paper"] == "PaperA"
    assert k["K05"]["relations"][0]["target_statement"].startswith("Lower weed pressure")
    d = a["designs"][0]
    assert d["tables"] == ["T1", "T2", "T3"] and {e["name"] for e in d["entities"]} >= {"Drip irrigation", "Site Beta"}
    assert {e["name"] for e in a["entities"]} >= {"Yield (t/ha)", "Water use (m3)", "Dominant weed type"}
    assert set(a["open_points"]) == {"K05", "K07"}
    assert set(a["limitations"]) == {"K06", "K04"} or set(a["limitations"]) == {"K06"}
    assert a["cites"] == [] and len(a["tables"]) == 3


def test_brief_cross_paper_links_and_citation_instructions(exp):
    b = P.build_brief(exp, "PaperB", {})
    k11 = next(x for x in b["knowledge"] if x["id"] == "K11")
    targets = {r["target"]: r for r in k11["relations"]}
    assert targets["K03"]["target_paper"] == "PaperA"
    assert targets["K03"]["target_statement"] == "Drip irrigation raised yield by 1.2 t/ha at Site Alpha."
    assert targets["K04"]["rel"] == "qualifies"
    c = b["cites"][0]
    assert (c["paper"], c["title"], c["year"], c["link_kind"], c["note"]) == (
        "PaperA", "Drip Irrigation and Tomato Yield", 2022, "extends", "adds a third site")
    by = {x["id"]: x for x in c["claims"]}
    assert by["K13"]["fidelity"] == "overstated" and "intentional" in by["K13"]["instruction"].lower()
    assert by["K13"]["original"].startswith("Drip irrigation raised") and by["K13"]["attributed"].endswith("yield.")
    assert "accurately" in by["K12"]["instruction"]
    assert "K12" not in {x["id"] for x in b["knowledge"]}
    assert "K14" in b["limitations"] and b["tables"] == []


def test_brief_conceptual_relations_and_links():
    s = S.conceptual()
    c = P.build_brief(s, "PaperC", {})
    k = {x["id"]: x for x in c["knowledge"]}
    assert k["K23"]["relations"] == [{"rel": "refines", "target": "K21", "target_paper": "PaperC",
                                      "target_statement": "A plaza is a paved public space bounded by buildings.",
                                      "target_paper_title": "A Taxonomy of Public Spaces"}]
    assert c["designs"] == [] and c["tables"] == [] and c["entities"] == []
    d = P.build_brief(s, "PaperD", {})
    k32 = next(x for x in d["knowledge"] if x["id"] == "K32")
    assert k32["relations"][0]["rel"] == "contradicts" and "one category" in k32["relations"][0]["target_statement"]
    assert k32["relations"][0]["target_paper"] == "PaperC"
    assert "K32" in d["open_points"]
    assert set(d["limitations"]) == {"K34"}
    cl = d["cites"][0]
    assert cl["link_kind"] == "refines" and cl["claims"][0]["original"].startswith("A plaza is a paved")


def test_build_briefs_all_papers(exp):
    assert set(P.build_briefs(exp, {})) == {"PaperA", "PaperB"}


def test_brief_overstated_fixture_instruction():
    b = P.build_brief(S.overstated(), "PaperD", {})
    c = b["cites"][0]["claims"][0]
    assert c["fidelity"] == "overstated" and "Do not correct" in c["instruction"]


# ---------------------------------------------------------------- check_paper

FILLER = " ".join(["The argument develops carefully across the cases and compares the competing views."] * 110)


def paper_md(brief, body="", cites=True, tables=True):
    title = brief["paper"]["title"]
    ph = "\n\n".join(f"[[TABLE {t['id']}]]" for t in brief["tables"]) if tables else ""
    names = " and ".join(c["title"] for c in brief["cites"]) if cites else ""
    refs = "\n".join(f"- {c['title']} ({c['year']})." for c in brief["cites"]) if cites else "- Someone (2001)."
    return (f"# {title}\n\n## Abstract\n\nShort summary. {names}\n\n## 1. Introduction\n\n{FILLER}\n\n{body}\n\n{ph}\n\n"
            f"## 2. Discussion\n\n{FILLER}\n\n## Conclusion\n\nDone.\n\n## References\n\n{refs}\n")


def test_clean_paper_passes(exp):
    for pid in ("PaperA", "PaperB"):
        b = P.build_brief(exp, pid, {})
        assert P.check_paper(paper_md(b, "Yield rose by 1.20 t/ha (120%) across 48 plots in 2022."), b, exp) == []


def test_required_parts_and_tables(exp):
    b = P.build_brief(exp, "PaperA", {})
    md = paper_md(b).replace("## Abstract", "## Overview").replace("[[TABLE T2]]", "")
    fails = " | ".join(P.check_paper(md, b, exp))
    assert "Abstract" in fails and "table T2" in fails
    md2 = paper_md(b).replace("[[TABLE T1]]", "[[TABLE T1]]\n\n[[TABLE T1]]\n\n[[TABLE T9]]")
    fails = " | ".join(P.check_paper(md2, b, exp))
    assert "table T1" in fails and "unknown placeholder" in fails
    assert any("too short" in f for f in P.check_paper("# Drip Irrigation and Tomato Yield\n\n## Abstract\n\nx", b, exp))


def test_id_filter_only_real_study_ids(exp):
    b = P.build_brief(exp, "PaperB", {})
    ok = paper_md(b, "A proposition is not a hypothesis H1, and X5 or Q10 are only labels.")
    assert not any("ids" in f for f in P.check_paper(ok, b, exp))
    for bad in ("As K13 says", "see PaperA", "entity N4", "the V3 value"):
        fails = P.check_paper(paper_md(b, bad), b, exp)
        assert any("never print them" in f for f in fails), bad
    # word boundary: K130 is not K13
    assert not any("never print" in f for f in P.check_paper(paper_md(b, "K130 is fine"), b, exp))


def test_numbers_rule(exp):
    b = P.build_brief(exp, "PaperA", {})
    good = "Yield rose 1.2, 0.60 and 120% (4.0 to 5.2); water fell 300 m3; 48 plots, 12 weeks, in 2021."
    assert not any("numbers" in f for f in P.check_paper(paper_md(b, good), b, exp))
    bad = P.check_paper(paper_md(b, "We saw 7.77 and 47 plots and 2031."), b, exp)
    msg = next(f for f in bad if "numbers" in f)
    assert "7.77" in msg and "47" in msg and "2031" in msg and "48" not in msg
    # table and section numbering do not count; references are not number-checked
    ok = paper_md(b, "See Table 1 and Section 3.2.").replace("- Someone (2001).", "- Someone (2001) pp. 4417-4429.")
    assert not any("numbers" in f for f in P.check_paper(ok, b, exp))


def test_no_urls_and_cites_by_title(exp):
    b = P.build_brief(exp, "PaperB", {})
    assert any("URLs" in f for f in P.check_paper(paper_md(b, "see https://example.org"), b, exp))
    fails = P.check_paper(paper_md(b, cites=False), b, exp)
    assert any("full title" in f for f in fails) and any("References must list" in f for f in fails)


# ---------------------------------------------------------------- writing

def test_published_passages_complete_paragraphs_and_fallback():
    md = ("# T\n\n## Abstract\n\nWe study irrigation.\n\n## Results\n\nDrip irrigation raised yield by 1.2 t/ha at Site "
          "Alpha, a clay field. This sentence ends only here.\n\nUnrelated paragraph about funding.\n\n"
          "## Conclusion\n\nWe conclude broadly.\n\n## References\n\n- x\n")
    got = P.published_passages(md, ["Drip irrigation raised yield by 1.2 t/ha at Site Alpha."])
    assert got == ["Drip irrigation raised yield by 1.2 t/ha at Site Alpha, a clay field. This sentence ends only here."]
    fb = P.published_passages(md, ["Quantum entanglement of pasta"])
    assert len(fb) == 2 and fb[0].startswith("## Abstract") and fb[1].startswith("## Conclusion")


def writer(briefs, study, log, mutate=None):
    """Mock writer: finds which paper from the brief in the prompt and answers with a valid paper."""
    def ask(prompt, effort=None):
        pid = "PaperB" if '"id": "PaperB"' in prompt else "PaperA"
        log.append((pid, prompt))
        md = paper_md(briefs[pid], "Drip irrigation raised yield by 1.2 t/ha at Site Alpha, a clay field.")
        return mutate(pid, md, len(log)) if mutate else md
    return ask


def test_generate_papers_order_published_passages_and_finalize(tmp_path, exp):
    briefs = P.build_briefs(exp, {})
    log = []
    cfg = Config(out=tmp_path, ask=writer(briefs, exp, log), workers=4)
    out = P.generate_papers(briefs, exp, cfg)
    assert [p for p, _ in log] == ["PaperA", "PaperB"]
    a_prompt, b_prompt = log[0][1], log[1][1]
    assert "published_passages" in b_prompt and "Drip irrigation raised yield by 1.2 t/ha at Site Alpha, a clay field." in b_prompt
    assert "Irrigation Choices Revisited" not in a_prompt           # the cited paper never sees its citer
    assert "[[TABLE T1]]" not in out["PaperA"] and out["PaperA"].count("**Table 1.**") == 1
    assert "5.200" in out["PaperA"] and out["PaperA"].rstrip().endswith(P.NOTICE)
    assert "intentional" in b_prompt.lower()                        # citation instruction reaches the writer


def test_generate_papers_repairs_bad_draft_with_complete_previous_answer(tmp_path, exp):
    briefs = P.build_briefs(exp, {})
    log = []
    cfg = Config(out=tmp_path, ask=writer(briefs, exp, log, lambda pid, md, n: md + "\nSee K03." if n == 1 else md), workers=1)
    P.generate_papers({"PaperA": briefs["PaperA"]}, exp, cfg)
    assert len(log) == 2 and "never print them" in log[1][1] and "See K03." in log[1][1]


def test_independent_papers_run_in_parallel_cited_first(tmp_path):
    s = S.conceptual()
    s["papers"].append(S.paper("PaperE", "Another Study", 2020, role="x"))
    s["papers"].sort(key=lambda p: p["year"])
    briefs = P.build_briefs(s, {})
    order = []

    def ask(prompt, effort=None):
        pid = next(p for p in briefs if f'"id": "{p}"' in prompt.split("Cited papers:")[0].split("Brief:")[1][:400])
        order.append(pid)
        return paper_md(briefs[pid])
    cfg = Config(out=tmp_path, ask=ask, workers=3)
    out = P.generate_papers(briefs, s, cfg)
    assert set(out) == {"PaperC", "PaperD", "PaperE"} and order.index("PaperC") < order.index("PaperD")


# ---------------------------------------------------------------- passages, splice, local repair

def small(b):
    """A finalized paper with an experiment table and two text paragraphs to edit."""
    return P._finalize(paper_md(b, "First claim stands here. Second claim follows it, e.g. in 2021."), b)


def test_passages_are_sentences_and_table_rows_and_match_the_text(exp):
    b = P.build_brief(exp, "PaperA", {})
    md = small(b)
    ps = P.passages(md)
    assert all(md[x["start"]:x["end"]] == x["text"] for x in ps)
    assert [x["id"] for x in ps] == [f"P{n:03d}" for n in range(1, len(ps) + 1)]
    texts = [x["text"] for x in ps]
    assert "First claim stands here." in texts and "Second claim follows it, e.g. in 2021." in texts   # no split at e.g.
    assert any(x["kind"] == "row" and x["text"].startswith("| Flood irrigation") for x in ps)
    assert not any(t.startswith(("#", "|---", "| Subject")) or "References" in t for t in texts)


def test_numbered_shows_ids_and_focus_hides_the_rest(exp):
    md = small(P.build_brief(exp, "PaperA", {}))
    assert "[P001]" in P.numbered(md)
    bl = next(b for b in P.blocks(md) if "First claim" in md[b["start"]:b["end"]])
    part = P.numbered(md, {bl["id"]})
    assert part.count("[P") == sum(x["block"] == bl["id"] for x in P.passages(md))
    assert "First claim stands here." in part and "Synthetic paper" not in part


def test_splice_remaps_unchanged_blocks_and_reports_changed_ones(exp):
    md = small(P.build_brief(exp, "PaperA", {}))
    bl = next(b for b in P.blocks(md) if "First claim" in md[b["start"]:b["end"]])
    later = next(x for x in P.passages(md) if x["start"] > bl["end"])
    new, changed, remap = P.splice(md, {bl["id"]: "A much longer replacement paragraph than before."})
    assert len(changed) == 1 and "A much longer replacement" in new
    a, z = remap((later["start"], later["end"]))
    assert new[a:z] == later["text"] and remap((bl["start"], bl["end"])) is None


def test_repair_blocks_sends_only_target_blocks_and_keeps_the_rest(tmp_path, exp):
    b = P.build_brief(exp, "PaperA", {})
    md = small(b)
    bl = next(x for x in P.blocks(md) if "First claim" in md[x["start"]:x["end"]])
    seen = []

    def ask(prompt, effort=None):
        seen.append(prompt)
        return json.dumps({"blocks": [{"id": bl["id"], "text": "First claim stands, nothing else."}]})
    cfg = Config(out=tmp_path, ask=ask)
    new, changed, remap, rejected = P.repair_blocks("PaperA", md, b, {bl["id"]: ["new_commitment: extra"]},
                                                    [{"statement": "k"}], cfg, exp)
    assert changed == {bl["id"]} and not rejected and "First claim stands, nothing else." in new
    assert new.replace("First claim stands, nothing else.", "First claim stands here. Second claim follows it, e.g. in 2021.") == md
    sent = seen[0].split("\nBlocks:\n")[1].split("\n\nKnowledge:")[0]
    assert "new_commitment: extra" in sent and "Conclusion" not in sent and P.NOTICE not in sent


def test_repair_blocks_rejects_an_edit_that_adds_a_check_failure(tmp_path, exp):
    b = P.build_brief(exp, "PaperA", {})
    md = small(b)
    bl = next(x for x in P.blocks(md) if "First claim" in md[x["start"]:x["end"]])
    bad = '{"blocks": [{"id": "%s", "text": "We saw 7.77 plots."}]}' % bl["id"]
    cfg = Config(out=tmp_path, ask=lambda p, effort=None: bad)
    new, changed, _, rejected = P.repair_blocks("PaperA", md, b, {bl["id"]: ["p"]}, [], cfg, exp)
    assert new == md and not changed and "numbers" in rejected[0]["fails"][0]
    heading = '{"blocks": [{"id": "%s", "text": "## A heading"}]}' % bl["id"]
    cfg = Config(out=tmp_path / "b", ask=lambda p, effort=None: heading)
    assert P.repair_blocks("PaperA", md, b, {bl["id"]: ["p"]}, [], cfg, exp)[3][0]["fails"] == [
        "a replacement is prose only: no headings, table rows, table placeholders or notice"]
