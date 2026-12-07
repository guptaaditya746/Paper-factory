"""Text handling: Markdown normalization, sentence splitting, name matching and numbers. No model calls."""
from __future__ import annotations

import pytest

from paperfactory import packs, text

WORLD = {"entities": {
    "DL19": {"kind": "dataset", "name": "TREC DL 2019", "aliases": ["DL 2019", "DL-19"], "fields": {}},
    "DL20": {"kind": "dataset", "name": "TREC DL 2020", "aliases": ["DL 2020"], "fields": {}},
    "M1": {"kind": "method", "name": "DepthGate", "aliases": [], "fields": {}},
    "B1": {"kind": "baseline", "name": "monoT5", "aliases": [], "fields": {}},
    "E1": {"kind": "encoder", "name": "bm25-lite", "aliases": [], "fields": {}}}}


def sents(md: str, w=WORLD) -> list[str]:
    return [s[2] for s in text.split_sents(md, text.split_rules(None, w))]


def test_lowercase_name_starts_a_sentence() -> None:
    md = "The run used 43 queries. bm25-lite scored every candidate first.\n"
    assert sents(md) == ["The run used 43 queries.", "bm25-lite scored every candidate first."]


def test_abbreviations_do_not_split() -> None:
    assert sents("As in Sec. 4 and Eq. 2, we compare against monoT5 et al. here.\n") == [
        "As in Sec. 4 and Eq. 2, we compare against monoT5 et al. here."]


def test_hard_wrapped_lines_are_one_sentence() -> None:
    md = "DepthGate re-ranks the candidates of\nBM25 on TREC DL 2019 with an adaptive depth.\n"
    assert sents(md) == ["DepthGate re-ranks the candidates of BM25 on TREC DL 2019 with an adaptive depth."]


def test_heading_list_and_table_are_never_merged_into_the_next_paragraph() -> None:
    md = ("## 2. Related Work\nRe-rankers read the query and passage jointly.\n\n"
          "| DepthGate on DL 2019 | nDCG@10 |\n|---|---|\n"
          "- monoT5 is the strongest baseline\n"
          "Next we turn to the setup.\n")
    p = text.normalize_paper(md)
    assert [u.kind for u in p.units] == ["heading", "paragraph", "cell", "cell", "item"]
    got = sents(md)
    assert "Re-rankers read the query and passage jointly." in got
    assert not any("Related Work" in s for s in got)
    assert "monoT5 is the strongest baseline Next we turn to the setup." in got


def test_one_normalization_for_paper_quote_and_span() -> None:
    md = "In “DepthGate” the **stopping head** reads\n_the scores_ — only.\n"
    p = text.normalize_paper(md)
    assert p.text == 'In "DepthGate" the stopping head reads the scores - only.'
    assert text.norm_text("In “DepthGate” the *stopping head* reads   the scores – only.") == p.text
    i = p.text.index("stopping")
    assert md[p.back[i]:p.back[i] + 8] == "stopping"
    s = text.split_sents(md, text.split_rules(None, WORLD))[0]
    assert p.text[s[0]:s[1]] == s[2]


def test_missing_text_rules_in_a_pack_is_a_clear_error() -> None:
    with pytest.raises(KeyError, match="text"):
        text.split_rules(packs.Field({"field": "x"}), WORLD)


def ids(t: str, w=WORLD) -> list[str]:
    return [m.eid for m in text.find_mentions(t, text.alias_table(w, None))]


def test_a_name_inside_a_longer_name_or_number_does_not_match() -> None:
    assert ids("Results on TREC DL 2019 and DL 2020.") == ["DL19", "DL20"]
    assert ids("Results on DL 2019.5 are not a dataset.") == []
    assert ids("DepthGates is another name.") == []


def test_aliases_and_leftmost_longest() -> None:
    assert ids("DL-19 and TREC DL 2020 with DepthGate over monoT5.") == ["DL19", "DL20", "M1", "B1"]


def test_numbers_in() -> None:
    got = [v for _, _, v in text.numbers_in("nDCG of 0.712 over 5 runs, 1,234 queries, -0.5 and 7.3-10.8; T5-3B")]
    assert got == ["0.712", "5", "1234", "-0.5", "7.3", "10.8"]
    assert text.canon("0.7120") == "0.712" and text.canon("1,000") == "1000" and text.canon("x") is None
