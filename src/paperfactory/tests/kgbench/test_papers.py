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
    assert head == ["Method", "Site Alpha", "Δ Site Alpha", "Site Beta", "Δ Site Beta"]      # row kind, contexts, deltas
    base, drip = body
    assert base[0].startswith("Flood irrigation") and drip[0].startswith("Drip irrigation")
    # every delta cell = (row - baseline row) computed from the printed values, and = the derived value, with its sign
    for col, d in ((1, 1.2), (3, 0.6)):
        printed = float(drip[col]) - float(base[col])
        assert abs(printed - d) < 1e-9 and drip[col + 1] == f"{d:+.1f}"
        assert base[col + 1] == "–"
    assert "Δ: difference from Flood irrigation." in t1["caption"]
    head2, body2 = rows(t2["markdown"])
    assert head2 == ["Method", "Value", "Δ vs Flood irrigation"]
    assert body2[1][2] == "-300" and float(body2[1][1]) - float(body2[0][1]) == -300


def test_each_value_in_exactly_one_cell_under_its_measure(exp):
    ts = {t["measure"]: t["markdown"] for t in P.render_tables(exp, "PaperA")}
    assert "| 5.2 |" in ts["Yield (t/ha)"] and "5.2" not in ts["Water use (m3)"]
    assert "| 600 |" in ts["Water use (m3)"] and "600" not in ts["Yield (t/ha)"]


def test_numbers_keep_the_precision_they_were_written_with():
    """Regression (simplified_legal_002): "about four percent" was printed as 4.000 and 0.9 beside 0.88 as 0.900."""
    assert (P._fmt(4.0), P._fmt(0.42), P._fmt(74), P._fmt(0.9, 2), P._fmt(0.39, 2, sign=True)) == ("4", "0.42", "74", "0.90", "+0.39")
    assert P._fmt(-0.02, 2, sign=True) == "-0.02" and P._fmt(0.0, 2, sign=True) == "0.00" and P._fmt("a|b") == "a/b"


def grid_study(conditions=("74 pairs, one model", "46 pairs, one model"), n=(74, 46)):
    """One design, two methods x two subsets, the condition text repeating the subset (as Haiku wrote it in 002)."""
    ent = [("N1", "method", "whole-text scoring", ""), ("N2", "method", "best-part scoring", ""),
           ("N3", "subset", "narrow items", ""), ("N4", "subset", "broad items", ""), ("N5", "metric", "hit rate", "")]
    vals = [("V1", "N1", "N3", 0, 0.42), ("V2", "N2", "N3", 0, 0.81), ("V3", "N1", "N4", 1, 0.88), ("V4", "N2", "N4", 1, 0.9)]
    s = {"id": "g", "papers": [S.paper("PaperA", "Grid", 2020)], "links": [],
         "entities": [{"id": i, "kind": k, "name": nm, "description": d, "unit": None} for i, k, nm, d in ent],
         "designs": [{"id": "X1", "paper": "PaperA", "kind": "comparison", "description": "d", "entities": ["N1", "N2"],
                      "baseline": {"subject": "N1", "condition": conditions[0]}}],
         "propositions": [S.prop("K01", "Result", "r", "PaperA", design="X1")],
         "measurements": [{"id": i, "design": "X1", "subject": su, "context": c, "condition": conditions[k], "measure": "N5",
                           "value": v, "n": n[k] if n else None, "pools": []} for i, su, c, k, v in vals]}
    from paperfactory.kgbench import study as st
    s["derived"] = st.compute_derived(s)
    return s


def test_a_condition_that_only_repeats_the_column_does_not_split_the_rows():
    """Regression (simplified_legal_002, Paper B): every (subject, condition) was its own row, so a 2 x 2 design became
    four rows with half of the cells empty. One row per subject, one column per context; sizes in the header."""
    (t,) = P.render_tables(grid_study(), "PaperA")
    head, body = rows(t["markdown"])
    assert head == ["Method", "narrow items (n = 74)", "Δ narrow items", "broad items (n = 46)", "Δ broad items"]
    assert body == [["whole-text scoring", "0.42", "–", "0.88", "–"], ["best-part scoring", "0.81", "+0.39", "0.90", "+0.02"]]
    assert "–" not in [c for r in body for c in (r[1], r[3])]                  # no empty value cell
    assert t["caption"].startswith("Hit rate by method and subset in the comparison.")
    assert "narrow items: 74 pairs, one model" in t["caption"] and t["kind"] == "results"


def test_empty_conditions_need_no_caption_note_and_constant_n_goes_to_the_caption():
    (t,) = P.render_tables(grid_study(conditions=("", ""), n=(60, 60)), "PaperA")
    head, _ = rows(t["markdown"])
    assert head[1] == "narrow items" and "Condition" not in t["caption"] and "n = 60" in t["caption"]


def test_measures_without_contexts_share_one_table_with_units_and_a_single_value_is_not_a_table():
    ent = [("N1", "system", "Alpha", None), ("N2", "system", "Beta", None), ("N3", "metric", "accuracy", "%"),
           ("N4", "metric", "latency", "ms"), ("N5", "metric", "agreement", None), ("N6", "group", "raters", None)]
    ms = [("V1", "X1", "N1", "N3", 71.5), ("V2", "X1", "N2", "N3", 80.25), ("V3", "X1", "N1", "N4", 12), ("V4", "X1", "N2", "N4", 30),
          ("V5", "X2", "N6", "N5", 0.71)]
    s = {"id": "m", "papers": [S.paper("PaperA", "M", 2020)], "links": [], "derived": [],
         "entities": [{"id": i, "kind": k, "name": nm, "description": "", "unit": u} for i, k, nm, u in ent],
         "designs": [{"id": "X1", "paper": "PaperA", "kind": "benchmark", "description": "d", "entities": [], "baseline": None},
                     {"id": "X2", "paper": "PaperA", "kind": "rating study", "description": "d", "entities": [], "baseline": None}],
         "propositions": [S.prop("K01", "Result", "r", "PaperA", design="X1")],
         "measurements": [{"id": i, "design": x, "subject": su, "context": None, "condition": "", "measure": me, "value": v,
                           "n": 3 if i == "V5" else None, "pools": []} for i, x, su, me, v in ms]}
    (t,) = P.render_tables(s, "PaperA")
    head, body = rows(t["markdown"])
    assert head == ["System", "accuracy (%)", "latency (ms)"]
    assert body == [["Alpha", "71.50", "12"], ["Beta", "80.25", "30"]]
    assert P.single_values(s, "PaperA") == [{"measure": "agreement", "of": "raters", "condition": "", "value": "0.71", "n": 3}]
    b = P.build_brief(s, "PaperA", {})
    assert b["values"] == P.single_values(s, "PaperA") and [t["id"] for t in b["tables"]] == ["T1"]


def test_descriptive_tables_are_printed_as_written_and_come_before_the_results(exp):
    s = copy.deepcopy(exp)
    s["tables"] = [{"id": "S1", "paper": "PaperA", "design": "X1", "kind": "protocol", "caption": "Field protocol",
                    "columns": ["Step", "Setting"], "rows": [["Plot size", "4 m x 4 m"], ["Plots", 48], ["Season", "one"]]},
                   {"id": "S2", "paper": "PaperA", "design": None, "kind": "category scheme", "caption": "Irrigation types.",
                    "columns": ["Type", "Criterion"], "rows": [["drip", "at the root"], ["flood", "whole field"]]}]
    ts = P.render_tables(s, "PaperA")
    assert [(t["id"], t["kind"]) for t in ts][:3] == [("T1", "category scheme"), ("T2", "protocol"), ("T3", "results")]
    assert ts[1]["caption"] == "Field protocol." and rows(ts[1]["markdown"]) == (["Step", "Setting"], [
        ["Plot size", "4 m x 4 m"], ["Plots", "48"], ["Season", "one"]])
    b = P.build_brief(s, "PaperA", {})
    md = paper_md(b, "The protocol used 48 plots of 4 m.")
    assert P.check_paper(md, b, s) == []                       # numbers of a descriptive table are allowed in the prose
    assert P.render_tables(exp, "PaperB") == []


def test_table_placeholder_must_stand_alone_and_finalize_never_fuses_a_table(exp):
    """Regression (simplified_legal_002, Paper C): the placeholder sat inside a sentence, so the caption and the
    last table row were fused with the prose."""
    b = P.build_brief(exp, "PaperA", {})
    md = paper_md(b).replace("[[TABLE T1]]", "The yields are in [[TABLE T1]]. They differ.")
    assert any("stands inside a sentence" in f for f in P.check_paper(md, b, exp))
    cut = paper_md(b).replace("[[TABLE T1]]", "The yields are shown in [[TABLE T1]]")
    assert any("stands inside a sentence" in f for f in P.check_paper(cut, b, exp))
    tail = paper_md(b).replace("[[TABLE T1]]", "The yields follow. [[TABLE T1]]")          # after a finished sentence: fine,
    assert P.check_paper(tail, b, exp) == []                                                # _finalize makes it a block
    assert "The yields follow.\n\n**Table 1.**" in P._finalize(tail, b)
    out = P._finalize("# T\n\nText before.\n[[TABLE T1]]\nText after, see Table T1 and Tables T2.\n", b)
    block = P._table_block(b["tables"][0])
    assert f"Text before.\n\n{block}\n\nText after, see Table 1 and Tables 2." in out
    assert P._to_template(P._finalize(paper_md(b), b), b).count("[[TABLE T1]]") == 1


def test_length_follows_the_amount_of_knowledge(exp):
    thin, rich = P.length(7, 1), P.length(26, 3)
    assert thin == {"words": [1050, 1417], "min_words": 787}
    assert rich["words"][0] == 3000 and rich["min_words"] == P.MIN_WORDS and P.length(200, 9)["words"][0] == 3500
    b = P.build_brief(exp, "PaperA", {})
    assert b["length"] == P.length(len(b["knowledge"]), len(b["tables"]))
    short = paper_md(b).replace(FILLER, " ".join(["word"] * 300))
    assert any(f"at least {b['length']['min_words']} words" in f for f in P.check_paper(short, b, exp))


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
    assert "| 5.2 |" in out["PaperA"] and out["PaperA"].rstrip().endswith(P.NOTICE)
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


def test_sentence_edits_touch_only_their_sentences_and_numbered_can_mark_single_passages():
    md = "# T\n\n## A\n\nFirst one here. The cause was X. Last one here.\n\n## B\n\nOther text stays.\n"
    ps = {x["id"]: x for x in P.passages(md)}
    assert [x["text"] for x in ps.values()][:3] == ["First one here.", "The cause was X.", "Last one here."]
    new, spans = P._apply_sentences(md, ps, {"P002": "The cause may be X."})
    assert new == md.replace("The cause was X.", "The cause may be X.") and new[slice(*spans["P002"])] == "The cause may be X."
    gone, spans = P._apply_sentences(md, ps, {"P002": "", "P003": "Last."})
    assert gone == "# T\n\n## A\n\nFirst one here. Last.\n\n## B\n\nOther text stays.\n" and spans["P002"][0] == spans["P002"][1]
    assert gone[slice(*spans["P003"])] == "Last."
    end, _ = P._apply_sentences(md, ps, {"P003": ""})
    assert "The cause was X.\n\n## B" in end                                   # no space left behind at the paragraph end
    shown = P.numbered(md, only={"P002"})
    assert "[P002] The cause was X." in shown and "[P001]" not in shown and "First one here." in shown and "[P004]" not in shown
    assert P._edit_fails("", sentence=True) == [] and P._edit_fails("") and P._edit_fails("| a |", sentence=True)
