"""Fixture questions (input format of inputs/webis/questions.yaml) and hand-written proposals in Sonnet's output
shape. No model call."""
from __future__ import annotations

from typing import Any

NO_SPEC = {"method": None, "by": None, "of": None, "near": None, "name": None}


def q(id_: str, type_: str, text: str, paper_type: str = "method", split: str = "locked", difficulty: Any = "D2",
      papers: str = "one", entities: dict[str, list[str]] | None = None, traps: list[str] | None = None
      ) -> dict[str, Any]:
    from paperfactory.planner.context import NOT_REPORTED
    nr = type_ in NOT_REPORTED
    return {"id": id_, "split": split, "status": "draft", "type": type_, "question": text, "paper_type": paper_type,
            "difficulty": None if nr else difficulty, "answerable": not nr, "papers": papers, "facts_needed": 1,
            "traps": traps or [], "entities": entities or {}, "note": ""}


def res(slot: str, about: str, dataset: str = "HarborQA", measure: str = "nDCG@10", paper: str = "A",
        kind: str = "method", setting: dict[str, Any] | None = None, difficulty: Any = "D2", **kw: Any
        ) -> dict[str, Any]:
    f = {"slot": slot, "kind": "result", "paper": paper, "about": about, "about_kind": kind, "dataset": dataset,
         "measure": measure, "setting": setting if setting is not None else {"depth": 100}, "without": None,
         "difficulty": difficulty, "aliases": [], "relative_to": None}
    f.update(kw)
    return f


def trap(slot: str, about: str, differs: list[str], **kw: Any) -> dict[str, Any]:
    f = res(slot, about, **kw)
    for k in ("difficulty", "aliases", "relative_to"):
        f.pop(k)
    f.update(role="distractor", differs_in=differs)
    return f


TIDE = {"name": "TideRank", "kind": "method", "aliases": ["TR"]}
HARBOR = {"name": "HarborQA", "kind": "dataset", "aliases": []}
HARBOR_RANGE = {"dataset": "HarborQA", "measure": "nDCG@10", "low": 0.38, "high": 0.66}

QUESTIONS = [
    q("Q1", "lookup", "What nDCG@10 does TideRank reach on HarborQA at depth 100?", difficulty="D2",
      entities={"methods": ["TideRank"], "datasets": ["HarborQA"], "measures": ["nDCG@10"]}),
    q("Q2", "effect", "Does TideRank improve nDCG@10 over BM25 on HarborQA, and is it significant?", difficulty="D1",
      split="practice", entities={"methods": ["TideRank"], "baselines": ["BM25"]}),
    q("Q3", "trend", "How does PoolCut's nDCG@10 on HarborQA change as the re-ranking depth grows?", difficulty="D2"),
    q("Q4", "near_miss", "What MRR@10 does TideRank reach on HarborQA?"),
    q("Q5", "lookup", "How many queries does the HarborQA collection have?", paper_type="collection",
      difficulty="D1", split="practice"),
    q("Q6", "conflict", "What nDCG@10 do papers report for monoT5 on HarborQA?", paper_type="method",
      papers="several", difficulty="D2"),
    q("Q7", "best", "Which system has the highest nDCG@10 on HarborQA among those compared?",
      paper_type="comparison", difficulty="D2"),
]

PROPOSALS: dict[str, Any] = {
    "Q1": {"question": "Q1", "papers": [{"slot": "A", "type": "method"}], "entities": [TIDE, HARBOR],
           "ranges": [HARBOR_RANGE],
           "facts": [res("f1", "TideRank", aliases=["TR"])],
           "traps": [trap("t1", "TideRank", ["dataset"], dataset="TREC DL 2019")], "spec": NO_SPEC},
    "Q2": {"question": "Q2", "papers": [{"slot": "A", "type": "method"}], "entities": [TIDE, HARBOR],
           "ranges": [HARBOR_RANGE],
           "facts": [res("f1", "TideRank", difficulty="D1", setting={"depth": 50}),
                     res("f2", "BM25", kind="baseline", difficulty="D1", setting={"depth": 50}),
                     {"slot": "f3", "kind": "test", "paper": "A", "between": ["f1", "f2"], "test": "paired t-test",
                      "difficulty": "D1"}],
           "traps": [], "spec": dict(NO_SPEC, method="TideRank")},
    "Q3": {"question": "Q3", "papers": [{"slot": "A", "type": "method"}],
           "entities": [{"name": "PoolCut", "kind": "method", "aliases": []}, HARBOR], "ranges": [HARBOR_RANGE],
           "facts": [res(f"f{i}", "PoolCut", setting={"depth": d}) for i, d in enumerate((10, 50, 100, 200), 1)],
           "traps": [], "spec": dict(NO_SPEC, by="depth")},
    "Q4": {"question": "Q4", "papers": [{"slot": "A", "type": "method"}], "entities": [TIDE, HARBOR],
           "ranges": [HARBOR_RANGE],
           "facts": [{"slot": "n1", "kind": "not_reported", "about": "TideRank", "about_kind": "method",
                      "dataset": "HarborQA", "measure": "MRR@10"}],
           "traps": [trap("t1", "TideRank", ["measure"], setting={"depth": 20})], "spec": dict(NO_SPEC, near="t1")},
    "Q5": {"question": "Q5", "papers": [{"slot": "A", "type": "collection"}], "entities": [HARBOR], "ranges": [],
           "facts": [{"slot": "f1", "kind": "count", "paper": "A", "group": "collection", "of": "HarborQA",
                      "field": "queries", "setting": {}, "difficulty": "D1", "aliases": []}],
           "traps": [], "spec": NO_SPEC},
    "Q6": {"question": "Q6", "papers": [{"slot": "A", "type": "method"}, {"slot": "B", "type": "method"}],
           "entities": [HARBOR], "ranges": [HARBOR_RANGE],
           "facts": [res("f1", "monoT5", kind="baseline", setting={"depth": 1000}),
                     res("f2", "monoT5", kind="baseline", paper="B", setting={"depth": 1000})],
           "traps": [], "spec": NO_SPEC},
    "Q7": {"question": "Q7", "papers": [{"slot": "A", "type": "comparison"}], "entities": [HARBOR],
           "ranges": [HARBOR_RANGE],
           "facts": [res(f"f{i}", n, kind="baseline", setting={"tuning": "default"})
                     for i, n in enumerate(("BM25", "ColBERT", "SPLADE"), 1)],
           "traps": [], "spec": NO_SPEC},
}

# v2 additions: effect of a setting on one system, a user-study count lookup with a count trap, and a near miss
# whose not_reported pair holds for one setting only
FENWICK = {"name": "FenwickNews", "kind": "dataset", "aliases": []}
FENWICK_RANGE = {"dataset": "FenwickNews", "measure": "nDCG@10", "low": 0.3, "high": 0.6}
QUESTIONS += [
    q("Q8", "effect", "Does tuning change the nDCG@10 of LanternDense on FenwickNews?", paper_type="comparison",
      difficulty="D1", split="practice", entities={"baselines": ["LanternDense"], "datasets": ["FenwickNews"]}),
    q("Q9", "lookup", "How many participants were kept in the Tessera user study?", paper_type="user_study",
      difficulty="D2", entities={"methods": ["Tessera"]}),
    q("Q10", "near_miss", "What nDCG@10 does PoolCut reach on the FenwickNews test split?"),
]
PROPOSALS.update({
    "Q8": {"question": "Q8", "papers": [{"slot": "A", "type": "comparison"}],
           "entities": [{"name": "LanternDense", "kind": "baseline", "aliases": []}, FENWICK],
           "ranges": [FENWICK_RANGE],
           "facts": [res("f1", "LanternDense", "FenwickNews", kind="baseline", difficulty="D1",
                         setting={"tuning": "default"}),
                     res("f2", "LanternDense", "FenwickNews", kind="baseline", difficulty="D1",
                         setting={"tuning": "tuned"}),
                     {"slot": "f3", "kind": "test", "paper": "A", "between": ["f2", "f1"], "test": "paired t-test",
                      "difficulty": "D1"}],
           "traps": [], "spec": dict(NO_SPEC, method="LanternDense", by="tuning", base="default")},
    "Q9": {"question": "Q9", "papers": [{"slot": "A", "type": "user_study"}],
           "entities": [{"name": "Tessera", "kind": "condition", "aliases": []},
                        {"name": "ShelfHunt task", "kind": "dataset", "aliases": []}],
           "ranges": [],
           "facts": [{"slot": "f1", "kind": "count", "paper": "A", "group": "study", "of": None, "field": "kept",
                      "setting": {}, "difficulty": "D2", "aliases": []}],
           "traps": [{"slot": "t1", "kind": "count", "role": "distractor", "differs_in": ["field"], "paper": "A",
                      "group": "study", "of": None, "field": "recruited", "setting": {}},
                     trap("t2", "Tessera", ["measure"], dataset="ShelfHunt task", measure="success rate",
                          kind="condition", setting={})],
           "spec": NO_SPEC},
    "Q10": {"question": "Q10", "papers": [{"slot": "A", "type": "method"}],
            "entities": [{"name": "PoolCut", "kind": "method", "aliases": []}, FENWICK], "ranges": [FENWICK_RANGE],
            "facts": [{"slot": "n1", "kind": "not_reported", "about": "PoolCut", "about_kind": "method",
                       "dataset": "FenwickNews", "measure": "nDCG@10", "setting": {"split": "test"}}],
            "traps": [trap("t1", "PoolCut", ["setting.split"], dataset="FenwickNews", setting={"split": "dev"})],
            "spec": dict(NO_SPEC, near="t1")},
})

# pilot fixes: a notebook question naming its team
ARG = {"name": "ArgSift-2026", "kind": "dataset", "aliases": []}
QUESTIONS += [
    dict(q("Q11", "lookup", "What rank did the best run of team Marlow Lab reach?", paper_type="notebook",
           difficulty="D1", split="practice"),
         entities={"settings": {"team": "Marlow Lab"}}),
]
PROPOSALS["Q11"] = {
    "question": "Q11", "papers": [{"slot": "A", "type": "notebook"}],
    "entities": [{"name": "Marlow-Run1", "kind": "run", "aliases": []}, ARG],
    "ranges": [{"dataset": "ArgSift-2026", "measure": "nDCG@10", "low": 0.25, "high": 0.65}],
    "facts": [{"slot": "f1", "kind": "count", "paper": "A", "group": "campaign", "of": "Marlow-Run1",
               "field": "rank", "setting": {}, "difficulty": "D1", "aliases": []}],
    "traps": [trap("t1", "Marlow-Run1", ["field"], dataset="ArgSift-2026", kind="run", setting={"phase": "final"})],
    "spec": NO_SPEC}
