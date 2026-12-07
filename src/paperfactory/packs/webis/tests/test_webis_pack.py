"""Webis pack: extractor on made-up page texts and on two real papers, and the pack loader (7 Dec 2026)."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from paperfactory import webis_extract as wx

PACK = Path(__file__).resolve().parents[1]


def _pack_module():
    """paperfactory.packs is still the module packs.py, so paperfactory.packs.webis cannot be imported by name
    yet (CONTRACT-NOTES.md); load the package from its file."""
    try:
        from paperfactory.packs.webis import load_pack, validate  # type: ignore[import-not-found]
        return load_pack, validate
    except ImportError:
        spec = importlib.util.spec_from_file_location("webis_pack", PACK / "__init__.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.load_pack, mod.validate


ACM_PAGES = [
    "A Made-Up Ranking Paper\nAlice Doe\nAbstract\nWe propose a ranker.\n1 INTRODUCTION\n"
    + "Ranking matters a great deal for search engines and users.\n" * 12
    + "2 RELATED WORK\n" + "Prior work studied many rankers on many collections.\n" * 10,
    "2 Doe et al.\n3 APPROACH\n" + "Our approach scores documents with a model.\n" * 10
    + "3.1 Scoring\nThe score is a sum.\ns(q, d) = sum w_i x_i (1)\n3.2 Training\nWe train it.\n"
    + "1 This is a footnote that should never become a section\n"
    + "Table 1: Effectiveness on TREC DL 2019 in nDCG@10. Best in bold.\nModel nDCG@10\nBM25 0.480\nOurs 0.700\n",
    "4 Doe et al.\n4 EVALUATION\n" + "We evaluate on two collections with BM25 as baseline.\n" * 10
    + "5 CONCLUSION\n" + "The ranker works well and is fast.\n" * 6
    + "REFERENCES\n[1] Alice Doe and Bob Roe. 2020. A study of ranking models. In Proceedings of SIGIR. 1–10.\n"
    "[2] Carl Poe. 2019. Another paper on retrieval evaluation. In Proceedings of ECIR. 11–20.\n"
    "[3] Dana Moe, Eve Zoe, and Finn Low. 2021. Dense retrieval at scale. CoRR abs/2101.00001.\n",
    "6 Doe et al.\nA Appendix Material\nMore tables.\n",
]


def test_headings_count_up_and_skip_running_headers():
    parsed = wx.parse(ACM_PAGES)
    titles = [s["title"] for s in parsed["sections"]]
    assert titles == ["INTRODUCTION", "RELATED WORK", "APPROACH", "EVALUATION", "CONCLUSION"]
    assert [h["title"] for h in parsed["subheadings"]] == ["Scoring", "Training"]
    assert all(s["words"] > 20 for s in parsed["sections"])


def test_captions_equations_references():
    parsed = wx.parse(ACM_PAGES)
    assert parsed["tables"] == 1
    assert parsed["captions"][0]["text"].startswith("Effectiveness on TREC DL 2019")
    assert parsed["equations"] == 1
    refs = parsed["references"]
    assert [r["year"] for r in refs] == [2020, 2019, 2021]
    assert refs[0]["authors"] == ["Alice Doe", "Bob Roe"]
    assert refs[0]["title"] == "A study of ranking models"
    assert refs[2]["authors"] == ["Dana Moe", "Eve Zoe", "Finn Low"]


def test_reference_shapes():
    lncs = wx.parse_reference("Bevendorff, J., Stein, B.: Elastic ChatNoir: Search Engine for the ClueWeb. "
                              "In: Advances in Information Retrieval. ECIR 2018. Springer (2018)")
    assert lncs and lncs["year"] == 2018 and lncs["title"].startswith("Elastic ChatNoir")
    assert lncs["authors"] == ["Bevendorff, J.", "Stein, B."]
    ceur = wx.parse_reference("H. Nanba, M. Okumura, Towards multi-paper summarization using reference "
                              "information, in: Proceedings of IJCAI 99, 1999, pp. 926–931.")
    assert ceur and ceur["year"] == 1999 and ceur["title"].startswith("Towards multi-paper")
    natbib = wx.parse_reference("Donna Harman. Information retrieval: The early years. Foundations and Trends "
                                "in Information Retrieval, 13(5):425–577, 2019.")
    assert natbib and natbib["year"] == 2019 and natbib["authors"] == ["Donna Harman"]


def test_unnumbered_fallback():
    pages = ["Title\nABSTRACT\nText.\nINTRODUCTION\n" + "Words here.\n" * 10,
             "RELATED WORK\n" + "More words.\n" * 10 + "CONCLUSION\n" + "End.\n" * 5,
             "REFERENCES\n[1] A. Author. 2020. Some title here. In Venue.\n"]
    parsed = wx.parse(pages)
    assert [s["title"] for s in parsed["sections"]] == ["INTRODUCTION", "RELATED WORK", "CONCLUSION"]
    assert all(s["number"] is None for s in parsed["sections"])


# real papers: WEBIS_CORPUS=<repo>/data/cache/webis (needs pypdf; PDF text is data, run pytest with python -I)
CORPUS = Path(os.environ.get("WEBIS_CORPUS", Path(__file__).resolve().parents[7] / "data" / "cache" / "webis"))
REAL = {"abbasiantaeb-2026-trec-ikat-2025": ["Introduction", "Related Work", "TREC iKAT 2025 Test Collection",
                                             "Results & Analyses", "Conclusion"],
        "schlatt-2025-tite-token-independent": ["Introduction", "Related Work", "Token-Independent Text Encoder",
                                                "Experiments and Results", "Conclusion"]}


@pytest.mark.parametrize("paper", sorted(REAL))
def test_real_papers(paper):
    pytest.importorskip("pypdf")
    pdf = CORPUS / "pdfs" / f"{paper}.pdf"
    if not pdf.is_file():
        pytest.skip(f"Webis corpus not found at {CORPUS} (set WEBIS_CORPUS)")
    parsed = wx.parse(wx.pdf_pages(pdf))
    assert [s["title"] for s in parsed["sections"]] == REAL[paper]
    assert parsed["tables"] >= 4
    assert len(parsed["references"]) >= 40


def test_load_pack_and_contract_shapes():
    load_pack, validate = _pack_module()
    pack = load_pack()
    assert len(pack["forms"]) >= 90
    # Aditya trims the lists by hand (dropped ids are kept apart with a reason), so only an upper bound holds.
    assert 0 < len(pack["donors"]["method"]) <= 25 and 0 < len(pack["donors"]["collection"]) <= 25
    assert not set(pack["donors"].get("dropped_by_aditya", {})) & set(pack["donors"]["method"] + pack["donors"]["collection"])
    assert {f"M{i}" for i in range(1, 7)} | {f"C{i}" for i in range(1, 8)} <= set(pack["catalogue"])
    assert pack["references"] and pack["ranges"]
    assert all(r["checked"] is False for r in pack["ranges"])
    # the loader catches a broken file
    broken = json.loads(json.dumps(pack))
    broken["forms"][0]["sections"][0]["kind"] = "nonsense"
    broken["donors"]["method"].append("no-such-paper")
    errors = validate(broken)
    assert any("nonsense" in e for e in errors) and any("no-such-paper" in e for e in errors)


# ---- synthetic form cards (comparison / user_study / notebook) ----

def _synth():
    import copy
    mod = _pack_module  # noqa: F841 (keeps loader import style)
    spec = importlib.util.spec_from_file_location("webis_pack_s", PACK / "__init__.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    forms = [json.loads(x) for x in (PACK / "forms.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    good = [json.loads(x) for x in (PACK / "forms_synthetic.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return m, m.real_bounds(forms), good, copy


def test_synthetic_cards_load_and_pass():
    load_pack, _ = _pack_module()
    pack = load_pack()
    ids = [c["id"] for c in pack["forms_synthetic"]]
    assert len(ids) == 9
    for t in ("comparison", "user_study", "notebook"):
        assert [i for i in ids if i.startswith(f"S-{t}-")] == [f"S-{t}-{n}" for n in (1, 2, 3)]
    m, bounds, good, _c = _synth()
    for c in good:
        assert m.check_synthetic_card(c, bounds) == [], c["id"]
        assert c["origin"] == "synthetic" and c["checked"] is False


def test_synthetic_cards_of_one_type_differ():
    _m, _b, good, _c = _synth()
    for t in ("comparison", "user_study", "notebook"):
        shapes = {tuple(s["title"] for s in c["sections"]) for c in good if c["type"] == t}
        assert len(shapes) == 3


def test_synthetic_check_rejects_bad_cards():
    m, bounds, good, copy = _synth()
    base = good[0]
    bad = copy.deepcopy(base)
    bad["sections"][2]["share"] += 0.1
    assert any("add up" in e for e in m.check_synthetic_card(bad, bounds))
    bad = copy.deepcopy(base)
    bad["sections"][-1]["kind"] = "other"
    assert any("not conclusion" in e for e in m.check_synthetic_card(bad, bounds))
    bad = copy.deepcopy(base)
    bad["sections"][0]["share"] += 0.2
    bad["sections"][4]["share"] -= 0.2
    assert any("intro section" in e and "outside" in e for e in m.check_synthetic_card(bad, bounds))
    bad = copy.deepcopy(base)
    bad["tables"] = 40
    assert any("tables 40" in e for e in m.check_synthetic_card(bad, bounds))
    bad = copy.deepcopy(base)
    bad["sections"] = [s for s in bad["sections"] if s["kind"] not in ("results", "analysis")]
    assert any("no results" in e for e in m.check_synthetic_card(bad, bounds))
