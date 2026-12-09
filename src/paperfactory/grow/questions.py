"""Questions with gold by code for the grown corpus.

    python -m paperfactory.grow questions --run runs/webis-grow --out <dir>

Every question comes from a family (what it tests), has one of the five question types (lookup, effect, best,
trend, list) and belongs to one research line of the world. The gold is computed here from the fact table, never
read off a paper: `answer` (value, name, set of names, set of values, trend, key points or an abstention),
`answer_facts` (the facts that decide it; `alternatives` when several sets of facts are equally good), `pool_facts`
(every candidate a justified answer must have looked at) and the scope the question names.

Split: lines 0-3 -> dev (used while building a QA system), lines 4-15 -> a second set built from the same
families ("template" set). The independent test set is written by someone else and checked by authored.py.
Question wording uses paraphrases for conditions ("out-of-the-box settings", "a thousand candidates") so that word
match alone does not find the row. A generator adds a question only when the facts it needs are there exactly once
(each one counts its matching facts); there is no proof beyond that, and the prose writer can still break a gold
that depends on a paper being silent (see write.py: unplanned sentences are cut, not proven absent).

Scoring policy carried in the gold: `abs_ok` (a difference may be given with either sign), `default` on a question
that does not say which setting it means (right: all values, or the plain one with a note that another exists),
`needs_qualification`, `abstain_ok`.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

DEFAULT_WORDS = ["with its out-of-the-box settings", "left at its standard configuration", "without any tuning"]
TUNED_WORDS = ["once its settings have been optimised on held-out validation queries",
               "after its parameters were fitted on the validation queries"]
ORD = {2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth"}


TYPE = {"lookup_table": "lookup", "lookup_prose": "lookup", "cond_tuned": "lookup", "cond_depth": "lookup", "alias": "lookup",
        "entity_run": "lookup", "group_lookup": "lookup", "stats_lookup": "lookup", "spread": "lookup", "interval": "lookup",
        "scope_table": "lookup", "damaged_lookup": "lookup", "best_rank": "lookup", "absent_measure": "lookup",
        "absent_entity": "lookup", "absent_condition": "lookup", "figure_only": "trend", "ambiguous": "lookup",
        "difference": "effect", "cross_table": "effect", "cross_paper_diff": "effect", "group_diff": "effect",
        "stats_diff": "effect", "incompatible": "effect",
        "named_compare": "best", "rank_best": "best", "rank_condition": "best", "runner_up": "best", "cond_unstated": "best",
        "damaged_rank": "best", "rank_vs_score": "best",
        "trend_table": "trend", "list_threshold": "list", "conflict_values": "list", "method_desc": "list"}


def direction(ys: list[float]) -> str:
    """The same words the QA engine uses for a series: rising, falling, flat, peak, dip, mixed."""
    ups = [b > a for a, b in zip(ys, ys[1:], strict=False)]
    downs = [b < a for a, b in zip(ys, ys[1:], strict=False)]
    top, low = ys.index(max(ys)), ys.index(min(ys))
    if all(ups):
        return "rising"
    if all(downs):
        return "falling"
    if not any(ups) and not any(downs):
        return "flat"
    if all(ups[:top]) and all(downs[top:]) and 0 < top < len(ys) - 1:
        return "peak"
    if all(downs[:low]) and all(ups[low:]) and 0 < low < len(ys) - 1:
        return "dip"
    return "mixed"


class Bank:
    def __init__(self, world: dict, facts: list[dict]) -> None:
        self.w, self.facts = world, facts
        self.by = {f["id"]: f for f in facts}
        self.tables, self.papers, self.lines = world["tables"], world["papers"], world["lines"]
        self.out: list[dict] = []

    def F(self, paper: str | None = None, about: str | None = None, measure: str | None = None, on: str | None = None,
          kind: str | None = "result", table: str | None = None, setting: dict | None = None, printed: bool = True,
          run_of: str | None = None) -> list[dict]:
        out = []
        for f in self.facts:
            if ((paper is None or f["paper"] == paper) and (about is None or f["about"] == about)
                    and (measure is None or f["measure"] == measure) and (on is None or f["on"] == on)
                    and (kind is None or f["kind"] == kind) and (table is None or f["where"].get("table") == table)
                    and (setting is None or f["setting"] == setting) and f["printed"] == printed
                    and (run_of is None or f["run_of"] == run_of)):
                out.append(f)
        return out

    def add(self, line: dict, family: str, question: str, gold: dict, tests: str) -> None:
        gold.setdefault("answer_facts", [])
        gold.setdefault("pool_facts", list(gold["answer_facts"]))
        if TYPE[family] == "effect" and gold["kind"] == "value":
            gold["abs_ok"] = True
        self.out.append({"line": line["n"], "family": family, "type": TYPE[family], "question": question, "tests": tests, "gold": gold})

    def title(self, pid: str) -> str:
        return f"\"{self.papers[pid]['title']}\""

    def main_tables(self, pid: str) -> list[dict]:
        return [t for t in self.tables.values() if t["paper"] == pid and t["kind"] == "results"
                and t["caption"].startswith(("Main results", "Results on"))]


def val(f: dict) -> float:
    return float(f["value"])


def top(fs: list[dict], n: int = 1, low: bool = False) -> dict | None:
    """The fact at position n by value, or None when its place is shared (tie) or there are too few."""
    order = sorted(fs, key=val, reverse=not low)
    if len(order) < n or [val(x) for x in order].count(val(order[n - 1])) > 1:
        return None
    return order[n - 1]


def ids(fs: list[dict]) -> list[str]:
    return [f["id"] for f in fs]


def method_questions(b: Bank, line: dict, pid: str, k: int) -> None:
    p = b.papers[pid]
    fl, X = p["flags"], p["flags"]["system"]
    (A, B, Z), (m1, m2), depth = line["sets"], line["measures"], line["depth"]
    base, large, T = f"{X}-base", f"{X}-large", b.title(pid)
    d, t, dd = {"params": "default", "depth": depth}, {"params": "tuned", "depth": depth}, {"params": "default", "depth": 1000}
    mains = b.main_tables(pid)
    main_ids = {t_["id"] for t_ in mains}
    in_main = lambda fs: [f for f in fs if f["where"].get("table") in main_ids]            # noqa: E731
    rng = random.Random(f"{pid}-q")
    bs = line["baselines"][:2 + (k == 0)]
    # --- lookup in a table
    fs = in_main(b.F(pid, base, m2, B))
    if len(fs) == 1 and len(b.F(None, base, m2, B)) == 1:
        b.add(line, "lookup_table", f"What {m2} does {base} achieve on {B}?",
              {"kind": "value", "answer": fs[0]["value"], "answer_facts": ids(fs)}, f"cell of a {fl['layout']} table")
    # --- lookup in prose only
    fs = b.F(pid, large, m1, Z)
    if len(fs) == 1 and len(b.F(None, large, m1, Z)) == 1:
        b.add(line, "lookup_prose", f"On the out-of-domain collection {Z}, what {m1} does {large} reach?",
              {"kind": "value", "answer": fs[0]["value"], "answer_facts": ids(fs)}, "number stated only in a sentence")
    # --- difference between two rows; the system has several rows, the default one is meant
    f1, f2 = in_main(b.F(pid, large, m1, A, setting=d)), in_main(b.F(pid, "BM25+RM3", m1, A))
    if len(f1) == 1 and len(f2) == 1:
        b.add(line, "difference", f"In {T}, how much higher is the {m1} of {large} on {A} than that of BM25+RM3, "
                                  f"taking {large} {rng.choice(DEFAULT_WORDS)} and at the paper's standard re-ranking depth?",
              {"kind": "value", "answer": f"{val(f1[0]) - val(f2[0]):.3f}", "answer_facts": ids(f1 + f2), "scope": {"papers": [pid]}},
              f"two rows; the system also has tuned/deeper rows (condition by {fl['cond']})")
    # --- best of named candidates
    if not fl["abbr"]:
        cands = [x for s in [*bs[:2], base] for x in in_main(b.F(pid, s, m2, B)) if x["setting"].get("params") != "tuned"]
        best = top(cands)
        if len(cands) == 3 and best:
            b.add(line, "named_compare", f"In {T}, which of {bs[0]}, {bs[1]} and {base} has the highest {m2} on {B}?",
                  {"kind": "name", "answer": best["about"], "value": best["value"], "answer_facts": [best["id"]],
                   "pool_facts": ids(cands), "scope": {"papers": [pid]}}, "three named rows")
    # --- best under a condition that most rows inherit from the setup section
    arms = [f for f in in_main(b.F(pid, None, m1, A))]
    default = [f for f in arms if f["setting"] in (d, {"params": "default"})]
    unstated = [f for f in arms if "params" not in f["setting"]]
    best_all, best_def = top(arms), top(default)
    if fl["params_stated"] and best_def and best_all and best_all["id"] != best_def["id"]:
        b.add(line, "rank_condition", f"In {T}, which system achieves the best {m1} on {A} if only runs with untuned, "
                                      f"default parameters at the paper's standard re-ranking depth are considered?",
              {"kind": "name", "answer": best_def["about"], "value": best_def["value"], "answer_facts": [best_def["id"]],
               "pool_facts": ids(default), "scope": {"papers": [pid]}, "trap": {"overall_best": best_all["id"]}},
              f"the overall best row is tuned or deeper (condition by {fl['cond']}); defaults come from the setup section")
    if not fl["params_stated"] and best_def:
        matter = [f for f in unstated if val(f) >= val(best_def)]
        b.add(line, "cond_unstated", f"In {T}, which system has the best {m1} on {A} among the runs that use default parameters?",
              {"kind": "name", "answer": best_def["about"], "value": best_def["value"], "answer_facts": [best_def["id"]],
               "pool_facts": ids(default + unstated), "scope": {"papers": [pid]},
               "unresolved": ids(unstated), "unresolved_matter": bool(matter), "needs_qualification": bool(matter)},
              "the paper never says which parameters the baselines use; " +
              ("a baseline with unknown settings scores higher, so the answer must be qualified" if matter else
               "every such baseline scores lower, so the answer is safe without resolving them"))
    # --- exhaustive list above a threshold
    if fl["params_stated"] and len(default) >= 4:
        order = sorted(default, key=val, reverse=True)
        n = rng.choice([2, 3])
        gap = val(order[n - 1]) - val(order[n])
        if gap >= 0.006:
            thr = f"{val(order[n]) + gap / 2:.3f}"
            b.add(line, "list_threshold", f"In {T}, which default-parameter runs at the standard re-ranking depth reach a {m1} "
                                          f"of at least {thr} on {A}?",
                  {"kind": "names", "answer": sorted(f["about"] for f in order[:n]), "answer_facts": ids(order[:n]),
                   "pool_facts": ids(default), "scope": {"papers": [pid]}}, "complete list; tuned and deeper rows do not count")
    # --- two tables of one paper
    abl = [f for f in b.F(pid, large, m1, A) if f["setting"].get("without")]
    fb = in_main(b.F(pid, bs[0], m1, A))
    if abl and len(fb) == 1:
        fa = rng.choice(abl)
        b.add(line, "cross_table", f"In {T}, what is the absolute difference in {m1} on {A} between {large} trained without "
                                   f"{fa['setting']['without']} and {bs[0]}?",
              {"kind": "value", "answer": f"{abs(val(fa) - val(fb[0])):.3f}", "answer_facts": [fa["id"], fb[0]["id"]],
               "scope": {"papers": [pid]}}, "one value from the ablation table, one from the main table")
    # --- condition stated by footnote, label or column
    ft = in_main(b.F(pid, large, m1, B, setting=t))
    if len(ft) == 1:
        b.add(line, "cond_tuned", f"In {T}, what {m1} does {large} reach on {B} {rng.choice(TUNED_WORDS)}?",
              {"kind": "value", "answer": ft[0]["value"], "answer_facts": ids(ft), "scope": {"papers": [pid]}},
              f"tuned row marked by {fl['cond']}")
    fd = in_main(b.F(pid, large, m2, A, setting=dd))
    if len(fd) == 1:
        b.add(line, "cond_depth", f"In {T}, what {m2} does {large} obtain on {A} when a thousand first-stage candidates are "
                                  f"re-ranked rather than the usual number?",
              {"kind": "value", "answer": fd[0]["value"], "answer_facts": ids(fd), "scope": {"papers": [pid]}},
              f"deeper row marked by {fl['cond']}")
    # --- abbreviation defined in the text
    if fl["abbr"]:
        fs = in_main(b.F(pid, bs[0], m2, B))
        if len(fs) == 1:
            b.add(line, "alias", f"In {T}, what {m2} does {bs[0]} achieve on {B}?",
                  {"kind": "value", "answer": fs[0]["value"], "answer_facts": ids(fs), "scope": {"papers": [pid]}},
                  f"the tables call the system {b.w['entities'][bs[0]]['abbr']}; the text defines the abbreviation")
    # --- the same system has several rows and the question does not say which
    rows = in_main(b.F(pid, large, m1, A))
    if len({f["value"] for f in rows}) >= 2:
        plain = [f for f in rows if f["setting"] == d]
        b.add(line, "ambiguous", f"In {T}, what {m1} does {large} obtain on {A}?",
              {"kind": "values", "answer": sorted({f["value"] for f in rows}), "answer_facts": ids(rows), "scope": {"papers": [pid]},
               **({"default": plain[0]["value"]} if len(plain) == 1 else {})},
              "default, tuned (and deeper) rows exist; right: every value with its condition, or the plain value with a note that another exists")
    # --- trend along the number of re-ranked candidates (papers that print the sweep as a table)
    sweep = next((t_ for t_ in b.tables.values() if t_["paper"] == pid and t_["kind"] == "sweep"), None)
    if sweep:
        ser = sorted(b.F(pid, large, m1, A, table=sweep["id"]), key=lambda f: f["setting"]["depth"])
        if len(ser) >= 3:
            ys = [val(f) for f in ser]
            b.add(line, "trend_table", f"In {T}, how does the {m1} of {large} on {A} change as more first-stage candidates are re-ranked?",
                  {"kind": "trend", "answer": direction(ys), "values": [f["value"] for f in ser], "steps": [str(f["setting"]["depth"]) for f in ser],
                   "answer_facts": ids(ser), "scope": {"papers": [pid]}}, "a series in its own table; the direction must be named")
    # --- absent: measure never reported, value only in a figure, condition never run
    if not b.F(None, large, "Recall@1000", A, printed=True) and not b.F(None, large, "Recall@1000", None):
        b.add(line, "absent_measure", f"What Recall@1000 does {large} achieve on {A}?",
              {"kind": "abstain", "reason": "not_reported", "near": ids(rows)}, "the system and the collection exist; the measure is never given for them")
    hid = b.F(pid, large, m1, A, printed=False)
    if hid:
        h_ = rng.choice(hid)
        b.add(line, "figure_only", f"In {T}, what {m1} does {large} reach on {A} when only the top {h_['setting']['depth']} "
                                   f"candidates are re-ranked (default parameters)?",
              {"kind": "abstain", "reason": "figure_only", "figure": h_["where"]["figure"], "hidden_value": h_["value"],
               "scope": {"papers": [pid]}}, "the value is only plotted in a figure")
    fz = b.F(pid, large, m1, Z)
    if len(fz) == 1 and not b.F(None, large, m1, Z, setting=t):
        b.add(line, "absent_condition", f"What {m1} does {large} reach on {Z} {TUNED_WORDS[1]}?",
              {"kind": "abstain", "reason": "condition_not_reported", "near": ids(fz)}, "only the default-parameter value on this collection is reported")
    # --- explicit table scope (papers with one table per collection)
    if fl["layout"] == "split" and len(mains) == 2:
        tb = mains[1]
        col = b.F(pid, None, m2, B, table=tb["id"])
        best = top(col)
        other = top(b.F(pid, None, m2, A, table=mains[0]["id"]))
        if best and other and best["value"] != other["value"]:
            b.add(line, "scope_table", f"According to Table {tb['n']} of {T}, what is the highest {m2} that any system reaches?",
                  {"kind": "value", "answer": best["value"], "answer_facts": [best["id"]], "pool_facts": ids(col),
                   "scope": {"papers": [pid], "tables": [tb["id"]]}, "trap": {"other_table_best": other["value"]}},
                  "another table of the same paper holds the same measure for another collection")
    # --- descriptive
    su = p["setup"]
    keys = [{"what": "first stage", "text": "BM25"}, {"what": "re-ranking depth", "value": str(su["depth"])},
            {"what": "runs", "value": str(su["runs"])}, {"what": "significance test", "text": su["test"].split(" ", 1)[1]},
            {"what": "hardware", "text": su["hardware"].split(" ", 1)[1]}]
    b.add(line, "method_desc", f"Describe the experimental protocol of {T}: which first-stage retriever is used, how many "
                               f"candidates are re-ranked, how often each configuration is trained, which significance test is "
                               f"applied and on what hardware the experiments ran.",
          {"kind": "points", "answer": keys, "scope": {"papers": [pid]},
           "answer_facts": ids(b.F(pid, X, None, kind="setup"))}, "five setup facts from one section and one table")


def comparison_questions(b: Bank, line: dict, pid: str) -> None:
    (A, B, Z), (m1, m2), depth, bs = line["sets"], line["measures"], line["depth"], line["baselines"]
    T = b.title(pid)
    d, t = {"params": "default", "depth": depth}, {"params": "tuned", "depth": depth}
    x1, x2 = f"{line['X'][0]}-large", f"{line['X'][1]}-large"
    main = next(t_ for t_ in b.tables.values() if t_["paper"] == pid and t_["caption"].startswith("Effectiveness on"))
    rep = next(t_ for t_ in b.tables.values() if t_["paper"] == pid and t_["kind"] == "reproduction")
    rng = random.Random(f"{pid}-q")
    dmg = main["damage"]
    col = [f for f in b.F(pid, None, m2, B, table=main["id"]) if f["setting"].get("params") == "default"]
    second = top(col, 2)
    if second and top(col, 1):
        b.add(line, "damaged_rank" if dmg else "runner_up",
              f"In {T}, which system has the second-highest mean {m2} on {B} among the rows that use default parameters?",
              {"kind": "name", "answer": second["about"], "value": second["value"], "answer_facts": [second["id"]],
               "pool_facts": ids(col), "scope": {"papers": [pid]}, **({"damage": dmg} if dmg else {})},
              (f"one row of the table is damaged ({dmg['kind']}); " if dmg else "") + "tuned rows must be left out; "
              + ("the table continues in a second block" if main["cont"] else "mean ± spread cells"))
    if dmg:
        fr = [f for f in b.F(pid, None, m1, B, table=main["id"]) if f["where"].get("row") == dmg["row"]]
        if len(fr) == 1:
            b.add(line, "damaged_lookup", f"In {T}, what mean {m1} does {fr[0]['about']} reach on {B} with default parameters?",
                  {"kind": "value", "answer": fr[0]["value"], "answer_facts": ids(fr), "scope": {"papers": [pid]}, "damage": dmg,
                   "abstain_ok": True}, f"the value sits in a damaged row ({dmg['kind']}); a flagged abstention is acceptable, a wrong value is not")
    # reported versus reproduced, across papers
    r_rep = [f for f in b.F(pid, x1, m1, A, table=rep["id"]) if f["extra"].get("reported_in")]
    r_own = [f for f in b.F(pid, x1, m1, A, table=rep["id"]) if not f["extra"].get("reported_in")]
    m1p = line["papers"]["method1"]
    orig = [f for f in b.F(m1p, x1, m1, A, setting=d) if f["where"].get("table") in {t_["id"] for t_ in b.main_tables(m1p)}]
    own_main = b.F(pid, x1, m1, A, table=main["id"], setting=d)
    if r_rep and r_own and orig and own_main and r_rep[0]["value"] != r_own[0]["value"]:
        diff = f"{abs(val(r_rep[0]) - val(r_own[0])):.3f}"
        delta = b.F(pid, x1, f"change in {m1}", A, kind="delta")
        b.add(line, "cross_paper_diff", f"How far apart are the {m1} that the original paper reports for {x1} on {A} "
                                        f"(default parameters) and the value measured in the reproducibility study {T}?",
              {"kind": "value", "answer": diff, "answer_facts": ids(r_rep + r_own),
               "alternatives": [ids(r_rep + r_own), ids(orig + own_main), ids(orig + r_own), ids(r_rep + own_main), ids(delta)]},
              "original and re-run value differ; the pair is in one table of the study or spread over two papers")
        allv = b.F(None, x1, m1, A, setting=d)
        allv = [f for f in allv if f["where"].get("table")]
        b.add(line, "conflict_values", f"Which values of {m1} have been reported for {x1} on {A} with default parameters at "
                                       f"the standard re-ranking depth? Give every distinct value found in the papers.",
              {"kind": "values", "answer": sorted({f["value"] for f in allv}), "answer_facts": ids(allv)},
              "the original value (repeated in two papers) and a different re-run value")
    # spread and interval
    fs = b.F(pid, bs[1], m1, A, table=main["id"], setting=d)
    if len(fs) == 1 and not (dmg and fs[0]["where"]["row"] == dmg["row"]):
        b.add(line, "spread", f"In {T}, what standard deviation is reported for the {m1} of {bs[1]} on {A} with default parameters?",
              {"kind": "value", "answer": f"{fs[0]['extra']['sd']:.3f}", "answer_facts": ids(fs), "scope": {"papers": [pid]},
               "trap": {"mean": fs[0]["value"]}}, "the cell holds mean ± spread; the spread is asked")
    ci = [f for f in b.F(pid, x2, None, Z) if f["extra"].get("ci")]
    if len(ci) == 1:
        b.add(line, "interval", f"In {T}, what is the upper end of the 95% confidence interval for {x2}'s {ci[0]['measure']} on {Z}?",
              {"kind": "value", "answer": f"{ci[0]['extra']['ci'][1]:.3f}", "answer_facts": ids(ci), "scope": {"papers": [pid]}},
              "the cell holds value [low, high]")
        # incompatible measure: the study reports another cut-off on this collection
        bm = b.F(pid, "BM25", ci[0]["measure"], Z)
        if not b.F(pid, x2, m1, Z) and ci[0]["measure"] != m1:
            b.add(line, "incompatible", f"In {T}, by how much does {x2} outperform BM25 in {m1} on {Z}?",
                  {"kind": "abstain", "reason": "measure_not_reported", "near": ids(ci + bm), "scope": {"papers": [pid]},
                   "trap": {"other_measure": ci[0]["measure"],
                            "difference_in_other_measure": f"{val(ci[0]) - val(bm[0]):.3f}" if bm else ""}},
                  f"the study gives {ci[0]['measure']} on this collection, not {m1}; another paper has {m1} but is out of scope")


def notebook_questions(b: Bank, line: dict, pid: str) -> None:
    p = b.papers[pid]
    camp, own, team = p["flags"]["campaign"], p["flags"]["own"], p["flags"]["team"]
    lead = next(t_ for t_ in b.tables.values() if t_["paper"] == pid and t_["kind"] == "leaderboard")
    off = {"stage": "official"}
    rng = random.Random(f"{pid}-q")
    mrr = b.F(pid, None, "MRR@10", camp, table=lead["id"])
    best, by_ndcg = top(mrr), top(b.F(pid, None, "nDCG@10", camp, table=lead["id"]))
    if best:
        b.add(line, "rank_best", f"Which run achieved the highest MRR@10 in the official results of the {camp}?",
              {"kind": "name", "answer": best["about"], "value": best["value"], "answer_facts": [best["id"]], "pool_facts": ids(mrr),
               "trap": {"first_by_ndcg": by_ndcg["about"] if by_ndcg else ""}},
              "whole leaderboard column" + (" over a continued table" if lead["cont"] else "") + "; the table is ordered by another measure")
    fs = b.F(pid, own[0], "nDCG@10", camp, setting=off)
    if len(fs) == 1:
        b.add(line, "entity_run", f"What nDCG@10 did the run {own[0]} obtain in the official evaluation of the {camp}?",
              {"kind": "value", "answer": fs[0]["value"], "answer_facts": ids(fs),
               "trap": {"near_name": b.F(pid, own[1], "nDCG@10", camp, setting=off)[0]["value"],
                        "validation": b.F(pid, own[0], "nDCG@10", camp, setting={"stage": "validation"})[0]["value"]}},
              "a run with a nearly identical name exists, and the same run has a validation score in another table")
    k = rng.choice([3, 4, 5, 6])
    rk = [f for f in b.F(pid, None, "rank", camp, kind="stat") if f["value"] == str(k) and f["where"].get("table") == lead["id"]]
    if len(rk) == 1:
        run = rk[0]["about"]
        fm = b.F(pid, run, "MRR@10", camp, setting=off)
        b.add(line, "rank_vs_score", f"Which run finished in {ORD[k]} place of the official {camp} ranking, and what was its MRR@10?",
              {"kind": "name_value", "answer": run, "value": fm[0]["value"], "answer_facts": ids(rk + fm),
               "alternatives": [ids(rk + fm), ids(fm)]},
              "rank column beside score columns; the row label is the third column")
    fb = b.F(pid, team, "best rank of own runs", camp, kind="stat")
    if fb:
        rows = [f for f in b.F(pid, None, "rank", camp, kind="stat") if f["about"] in own]
        b.add(line, "best_rank", f"What was the best position that team {team} reached in the official {camp} ranking?",
              {"kind": "value", "answer": fb[0]["value"], "answer_facts": ids(fb),
               "alternatives": [ids(fb), [min(rows, key=val)["id"]]]}, "stated in prose and derivable from the rank column")


def resource_questions(b: Bank, line: dict, pid: str) -> None:
    A, B, Z = line["sets"]
    p = b.papers[pid]
    fj = b.F(pid, B, "relevance judgments", kind="stat")
    if len(fj) == 1:
        b.add(line, "stats_lookup", f"How many relevance judgments were collected for {B}?",
              {"kind": "value", "answer": fj[0]["value"], "answer_facts": ids(fj)},
              ("transposed table; " if p["flags"]["transposed"] else "") + "number printed with thousands separators")
    qa, qz = b.F(pid, A, "queries", kind="stat"), b.F(pid, Z, "queries", kind="stat")
    if len(qa) == 1 and len(qz) == 1 and qa[0]["value"] != qz[0]["value"]:
        b.add(line, "stats_diff", f"How many more queries does the larger of {A} and {Z} have than the smaller one?",
              {"kind": "value", "answer": str(abs(int(val(qa[0])) - int(val(qz[0])))), "answer_facts": ids(qa + qz)},
              "difference of two counts")
    keys = [{"what": "pooled systems", "value": b.F(pid, A, "pooled systems", kind="setup")[0]["value"]},
            {"what": "assessors", "value": b.F(pid, A, "assessors", kind="setup")[0]["value"]},
            {"what": "scale", "text": p["flags"]["scale"].split(" ", 1)[1]},
            {"what": "agreement", "value": b.F(pid, A, "Fleiss' kappa", kind="stat")[0]["value"]}]
    b.add(line, "method_desc", f"How were the relevance judgments of {A} and {B} produced: from how many systems were the pools "
                               f"built, how many assessors judged, on what scale, and how well did the assessors agree?",
          {"kind": "points", "answer": keys, "scope": {"papers": [pid]},
           "answer_facts": ids(b.F(pid, A, None, kind="setup") + b.F(pid, A, "Fleiss' kappa", kind="stat"))},
          "four facts stated only in prose")


def user_questions(b: Bank, line: dict, pid: str) -> None:
    p = b.papers[pid]
    ui, basis, T = p["flags"]["ui"], p["flags"]["basis"], b.title(pid)
    fs = b.F(pid, ui, "task time", None, setting={"group": "novice"})
    if len(fs) == 1:
        b.add(line, "group_lookup", f"How long did novice participants need per task on average with {ui}?",
              {"kind": "value", "answer": fs[0]["value"], "answer_facts": ids(fs)},
              "row group (participant group) above the interface rows; cell holds mean ± spread")
    f1 = b.F(pid, ui, "SUS", None, setting={"group": "expert"})
    f2 = b.F(pid, basis, "SUS", None, setting={"group": "expert"})
    if len(f1) == 1 and len(f2) == 1:
        b.add(line, "group_diff", f"In {T}, by how many SUS points does {ui} differ from {basis} among expert participants?",
              {"kind": "value", "answer": f"{abs(val(f1[0]) - val(f2[0])):.1f}", "answer_facts": ids(f1 + f2), "scope": {"papers": [pid]}},
              "two rows of the same row group")
    kept = b.F(pid, "participants", "analysed", kind="stat")
    if kept:
        b.add(line, "stats_lookup", f"In {T}, how many participants remained in the analysis after exclusions?",
              {"kind": "value", "answer": kept[0]["value"], "answer_facts": ids(kept), "scope": {"papers": [pid]}},
              "recruited and excluded counts are stated nearby")


def build(world: dict, facts: list[dict]) -> list[dict]:
    b = Bank(world, facts)
    for line in world["lines"]:
        ps = line["papers"]
        method_questions(b, line, ps["method1"], 0)
        method_questions(b, line, ps["method2"], 1)
        comparison_questions(b, line, ps["comparison"])
        notebook_questions(b, line, ps["notebook"])
        if "resource" in ps:
            resource_questions(b, line, ps["resource"])
        else:
            user_questions(b, line, ps["user_study"])
        A, (m1, _m2) = line["sets"][0], line["measures"]
        ghost = ["Quorvane", "Zephyrank", "Halcytor", "Myrendex"][line["n"] % 4] + "-large"
        b.add(line, "absent_entity", f"What {m1} does {ghost} reach on {A}?",
              {"kind": "abstain", "reason": "not_found"}, "no paper mentions this system")
    return b.out


def choose(cands: list[dict], lines: set[int], per_family: int, seed: int, prefix: str) -> list[dict]:
    """Up to `per_family` questions per family from the given lines, spread over lines; ids prefix+number."""
    rng = random.Random(seed)
    out = []
    for fam in sorted({c["family"] for c in cands}):
        pool = [c for c in cands if c["family"] == fam and c["line"] in lines]
        rng.shuffle(pool)
        seen: set[int] = set()
        picked = [c for c in pool if not (c["line"] in seen or seen.add(c["line"]))][:per_family]
        picked += [c for c in pool if c not in picked][:per_family - len(picked)]
        out += picked
    out.sort(key=lambda c: (c["family"], c["line"], c["question"]))
    return [{"qid": f"{prefix}{i:02d}", **c} for i, c in enumerate(out, 1)]


def save(run: Path, out: Path, dev_per: int = 1, held_per: int = 2, seed: int = 5) -> dict:
    world = json.loads((run / "world.json").read_text(encoding="utf-8"))
    facts = [json.loads(x) for x in (run / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    by = {f["id"]: f for f in facts}
    cands = build(world, facts)
    sets = {"dev": choose(cands, {0, 1, 2, 3}, dev_per, seed, "d"),
            "heldout": choose(cands, set(range(4, len(world["lines"]))), held_per, seed, "h")}
    out.mkdir(parents=True, exist_ok=True)
    info: dict[str, Any] = {"candidates": len(cands)}
    for name, qs in sets.items():
        gold = {}
        for q in qs:
            g = dict(q["gold"])
            used = set(g["answer_facts"]) | set(g["pool_facts"]) | {x for alt in g.get("alternatives", []) for x in alt} | set(g.get("near", []))
            g["facts"] = {i: {k: by[i][k] for k in ("paper", "about", "measure", "on", "setting", "value", "shown", "spans", "where")} for i in sorted(used)}
            gold[q["qid"]] = {"family": q["family"], "type": q["type"], "tests": q["tests"], "line": q["line"], "question": q["question"],
                              "derived_by": "code (paperfactory.grow.questions over facts.jsonl)", **g}
        (out / f"{name}.questions.jsonl").write_text("".join(json.dumps({"qid": q["qid"], "question": q["question"]}, ensure_ascii=False) + "\n" for q in qs), encoding="utf-8")
        gtxt = json.dumps(gold, ensure_ascii=False, indent=1)
        (out / f"{name}.gold.json").write_text(gtxt, encoding="utf-8")
        (out / f"{name}.gold.sha256").write_text(hashlib.sha256(gtxt.encode()).hexdigest() + "\n", encoding="utf-8")
        info[name] = {"questions": len(qs), "families": len({q["family"] for q in qs})}
    return info
