"""Planner checks with good and bad proposals, the repair loop, determinism and gold recomputation (no model)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from paperfactory import ir
from paperfactory.export.gold import answer_for, same_answer
from paperfactory.planner import build as B
from paperfactory.planner.check import check, plan_question
from paperfactory.planner.context import load_known
from paperfactory.planner.propose import FixtureProposer, parse_reply, user_prompt
from paperfactory.planner.tests.fixtures import PROPOSALS, QUESTIONS

KNOWN = load_known()
QS = {x["id"]: x for x in QUESTIONS}


@pytest.mark.parametrize("qid", sorted(PROPOSALS))
def test_good_proposals_pass(qid):
    assert check(PROPOSALS[qid], QS[qid], KNOWN) == []


def bad(qid, edit):
    p = copy.deepcopy(PROPOSALS[qid])
    edit(p)
    return check(p, QS[qid], KNOWN)


def has(errs, words):
    return any(words in e for e in errs), errs


def test_real_name_cannot_be_declared_new():
    ok, errs = has(bad("Q1", lambda p: p["entities"].append({"name": "MS MARCO Passage", "kind": "dataset"})),
                   "already a known")
    assert ok, errs
    ok, errs = has(bad("Q1", lambda p: p["entities"].append({"name": "Robust04x", "kind": "dataset"})),
                   "real name")
    assert ok, errs


def test_range_bounds_and_width():
    def wide(p):
        p["ranges"][0].update(low=0.1, high=0.9)
    assert has(bad("Q1", wide), "width")[0]

    def out(p):
        p["ranges"][0].update(low=0.5, high=1.2)
    assert has(bad("Q1", out), "<= 1")[0]

    def none(p):
        p["ranges"] = []
    assert has(bad("Q1", none), "has no range")[0]


def test_no_numbers_from_the_model():
    def val(p):
        p["facts"][0]["value"] = 0.61
    assert has(bad("Q1", val), "Additional properties")[0]


def test_type_rules():
    two = bad("Q7", lambda p: [p["facts"].pop(), p["facts"].pop()])
    assert has(two, "best question needs 2+")[0], two
    trend = bad("Q3", lambda p: [p["facts"].pop(), p["facts"].pop()])
    assert has(trend, "trend needs 3+")[0], trend

    def one_paper(p):
        p["facts"][1]["paper"] = "A"
    assert has(bad("Q6", one_paper), "2+ different paper")[0]

    def no_near(p):
        p["spec"]["near"] = None
    assert has(bad("Q4", no_near), "spec.near")[0]

    def reported(p):
        p["traps"][0]["measure"] = "MRR@10"
        p["ranges"].append({"dataset": "HarborQA", "measure": "MRR@10", "low": 0.3, "high": 0.6})
    assert has(bad("Q4", reported), "report the pair")[0]

    def effect_two_methods(p):
        p["facts"][1].update(about="TideRank", about_kind="method")
    assert has(bad("Q2", effect_two_methods), "one result of")[0]


def test_difficulty_rules():
    def d1_alias(p):
        p["facts"][0].update(difficulty="D1")
    errs = bad("Q1", d1_alias)
    assert has(errs, "aliases are only")[0] and has(errs, "hardest fact")[0], errs

    def d4(p):
        p["facts"][0].update(difficulty="D4")
    assert has(bad("Q1", d4), "relative_to")[0]


def test_count_in_wrong_paper_type():
    def wrong(p):
        p["papers"][0]["type"] = "method"
    assert has(bad("Q5", wrong), "collection counts sit")[0]


def test_repair_loop_keeps_attempts():
    broken = copy.deepcopy(PROPOSALS["Q1"])
    broken["ranges"] = []
    prop = FixtureProposer({"Q1": [broken, broken, PROPOSALS["Q1"]]})
    r = plan_question(QS["Q1"], KNOWN, prop)
    assert r["ok"] and len(r["attempts"]) == 3 and r["attempts"][0]["errors"]
    prop = FixtureProposer({"Q1": [broken]})
    r = plan_question(QS["Q1"], KNOWN, prop)
    assert not r["ok"] and len(r["attempts"]) == 3      # first try + at most 2 repairs


def test_parse_reply_and_prompt():
    assert parse_reply('```json\n{"a": 1}\n```')[0] == {"a": 1}
    assert parse_reply("no json")[0] is None
    u = user_prompt(QS["Q1"], KNOWN, ["x"], {"p": 1})
    assert '"errors"' in u and "TREC DL 2019" in u


def test_significance_rule():
    a = {"value": 0.62, "spread": 0.01}
    b = {"value": 0.55, "spread": 0.01}
    s = B.significance("paired t-test", a, b, 5, 1.0)
    assert s["significant"] and s["p"] < 0.05
    s = B.significance("paired t-test", {"value": 0.551, "spread": 0.02}, b, 5, 1.0)
    assert not s["significant"] and s["p"] > 0.05
    assert abs(B.t_p_two_sided(2.776, 4) - 0.05) < 0.001       # t(4) critical value


def run(tmp: Path, seed: int = 7):
    return B.build(QUESTIONS, tmp, seed, FixtureProposer(PROPOSALS), KNOWN, workers=1)


def test_build_end_to_end(tmp_path):
    r = run(tmp_path)
    assert r["ok"], json.dumps(r["checks"], indent=1)
    world = json.loads((tmp_path / "world.json").read_text())
    assert ir.check_world(world, KNOWN.forbidden) == []
    gold = [json.loads(x) for x in (tmp_path / "gold.jsonl").read_text().splitlines()]
    assert len(gold) == len(QUESTIONS)
    rows = {json.loads(x)["id"]: json.loads(x) for x in (tmp_path / "questions.jsonl").read_text().splitlines()}
    # gold recomputes from the written world
    for g in gold:
        ans, probs = answer_for(rows[g["id"]], world)
        assert not probs and same_answer(ans, g["answer"]), (g["id"], probs)
    by = {g["id"]: g for g in gold}
    assert by["Q4"]["not_reported"] and by["Q4"]["answer"]["near"]
    assert "significant" in by["Q2"]["answer"]
    assert by["Q3"]["answer"]["direction"] in ("up", "down")
    assert len(by["Q6"]["answer"]["values"]) == 2 and len(by["Q6"]["papers"]) == 2
    assert isinstance(by["Q5"]["answer"]["value"], int)
    names = json.loads((tmp_path / "names_added.json").read_text())["items"]
    assert {n["name"] for n in names} == {"TideRank", "HarborQA", "PoolCut", "FenwickNews", "LanternDense",
                                          "Tessera", "ShelfHunt task", "Marlow-Run1", "ArgSift-2026", "Marlow Lab"}
    assert all(n["origin"] == "synthetic" for n in names)
    ranges = [json.loads(x) for x in (tmp_path / "ranges_added.jsonl").read_text().splitlines()]
    assert [(x["dataset"], x["measure"]) for x in ranges] == [("HarborQA", "nDCG@10"), ("FenwickNews", "nDCG@10"),
                                                           ("ArgSift-2026", "nDCG@10")]
    plans = sorted(p.name for p in (tmp_path / "plans").glob("*.json"))
    assert len(plans) == 20
    p1 = json.loads((tmp_path / "plans" / "P1.json").read_text())
    assert p1["type"] == "method" and p1["donor"]
    donors = [json.loads(p.read_text())["donor"] for p in sorted((tmp_path / "plans").glob("*.json"))]
    assert None not in donors and len(set(donors)) == 20          # forms_synthetic.jsonl covers the new types
    assert json.loads((tmp_path / "plans" / "P20.json").read_text())["donor"] == "S-notebook-2"
    # one value per (about, dataset, measure, setting): Q1's TideRank fact and Q4's trap share nothing they should not
    assert r["checks"]["practice_locked_shared_facts"] == []


def test_same_seed_same_files(tmp_path):
    run(tmp_path / "a")
    run(tmp_path / "b")
    run(tmp_path / "a")                  # rerun into a frozen folder
    files = sorted(p.relative_to(tmp_path / "a") for p in (tmp_path / "a").rglob("*") if p.is_file()
                   and p.name != "run-log.json")
    assert files
    for f in files:
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes(), f
    run(tmp_path / "c", seed=8)
    assert (tmp_path / "c" / "world.json").read_bytes() != (tmp_path / "a" / "world.json").read_bytes()


def test_frozen_range_wins(tmp_path):
    run(tmp_path)
    changed = copy.deepcopy(PROPOSALS)
    changed["Q1"]["ranges"][0].update(low=0.2, high=0.4)
    B.build(QUESTIONS, tmp_path, 7, FixtureProposer(changed), KNOWN, workers=1)
    ranges = [json.loads(x) for x in (tmp_path / "ranges_added.jsonl").read_text().splitlines()]
    assert ranges[0]["low"] == 0.38


def test_world_rules_catch_broken_counts_and_tests(tmp_path):
    run(tmp_path)
    world = json.loads((tmp_path / "world.json").read_text())
    t = next(f for f in world["facts"] if f["kind"] == "test")
    t["significant"] = not t["significant"]
    errs = ir.check_world(world)
    assert any("significant" in e for e in errs) or "p" not in t, errs
    w = json.loads((tmp_path / "world.json").read_text())
    w["facts"].append({"id": "N99", "kind": "count", "role": "background", "questions": [], "group": "study",
                       "paper": "P1", "of": None, "field": "recruited", "value": 30, "unit": "", "decimals": 0})
    w["facts"].append({"id": "N98", "kind": "count", "role": "background", "questions": [], "group": "study",
                       "paper": "P1", "of": None, "field": "excluded", "value": 3, "unit": "", "decimals": 0})
    w["facts"].append({"id": "N97", "kind": "count", "role": "background", "questions": [], "group": "study",
                       "paper": "P1", "of": None, "field": "kept", "value": 28, "unit": "", "decimals": 0})
    assert any("kept 28" in e for e in ir.check_world(w))


def test_v2_shapes(tmp_path):
    r = run(tmp_path)
    assert r["ok"], json.dumps(r["checks"], indent=1)
    gold = {json.loads(x)["id"]: json.loads(x) for x in (tmp_path / "gold.jsonl").read_text().splitlines()}
    world = json.loads((tmp_path / "world.json").read_text())
    facts = {f["id"]: f for f in world["facts"]}
    # effect of a setting on one system: verdict, differs_in, delta = tuned - default
    a = gold["Q8"]["answer"]
    assert a["differs_in"] == ["tuning"] and a["verdict"] in ("improves", "worsens", "no_difference")
    st = a["studies"][0]
    assert st["setting"] == {"tuning": ["default", "tuned"]} and "significant" in a
    tuned, default = facts[st["method_fact"]], facts[st["comparator_fact"]]
    assert tuned["setting"]["tuning"] == "tuned" and default["setting"]["tuning"] == "default"
    # user study: kept = recruited - excluded (recruited is a trap fact in the same paper)
    kept = gold["Q9"]["answer"]["value"]
    rec = next(f for f in world["facts"] if f["kind"] == "count" and f["field"] == "recruited")
    assert rec["role"] == "distractor" and rec["value"] > kept
    # not reported for one setting only: the dev-split trap does not clash
    absent = next(f for f in world["facts"] if f["kind"] == "absence" and f.get("setting"))
    assert absent["setting"] == {"split": "test"} and gold["Q10"]["not_reported"]


def test_absence_check_is_setting_aware(tmp_path):
    run(tmp_path)
    world = json.loads((tmp_path / "world.json").read_text())
    absent = next(f for f in world["facts"] if f["kind"] == "absence" and f.get("setting"))
    assert ir.check_world(world) == []
    absent["setting"] = {"split": "dev"}          # now the dev-split trap reports it
    assert any("says not reported" in e for e in ir.check_world(world))


def test_setting_effect_gold_rules():
    from paperfactory.export.gold import answer_for as af
    w = {"entities": {"m": {"fields": {}}}, "studies": {"S1": {"paper": "P1"}}, "facts": [
        {"id": "R1", "kind": "result", "study": "S1", "about": {"baseline": "x"}, "dataset": "d", "measure": "m",
         "value": 0.50, "spread": 0.01, "decimals": 2, "setting": {"tuning": "default"}},
        {"id": "R2", "kind": "result", "study": "S1", "about": {"baseline": "x"}, "dataset": "d", "measure": "m",
         "value": 0.55, "spread": 0.01, "decimals": 2, "setting": {"tuning": "tuned"}}]}
    q = {"id": "e", "type": "effect", "facts": ["R1", "R2"], "spec": {"method": "x", "by": "tuning", "base": "default"}}
    a, p = af(q, w)
    assert not p and a["verdict"] == "improves" and a["delta"] == 0.05 and a["differs_in"] == ["tuning"]
    a, p = af(dict(q, spec={"method": "x", "by": "tuning", "base": "tuned"}), w)
    assert not p and a["verdict"] == "worsens"
    w["facts"][1]["setting"]["split"] = "dev"      # differs in two keys
    assert af(q, w)[1]


def test_setting_effect_check():
    def no_base(p):
        p["spec"]["base"] = None
    assert has(bad("Q8", no_base), "spec.base")[0]

    def two_keys(p):
        p["facts"][1]["setting"]["split"] = "dev"
    assert has(bad("Q8", two_keys), "differ only")[0]


def test_conflict_fact_takes_an_existing_value(tmp_path):
    from paperfactory.planner.tests.fixtures import trap
    props = copy.deepcopy(PROPOSALS)       # Q1 (drawn first) plants monoT5 at the key Q6's conflict uses
    props["Q1"]["traps"].append(trap("t2", "monoT5", ["about"], kind="baseline", setting={"depth": 1000}))
    r = B.build(QUESTIONS, tmp_path, 7, FixtureProposer(props), KNOWN, workers=1)
    assert r["ok"], json.dumps(r["checks"], indent=1)


def test_listed_baseline_must_be_declared_a_baseline():
    qq = dict(QS["Q1"], entities={"baselines": ["TideRank"]})
    assert any("declare it as a baseline" in e for e in check(PROPOSALS["Q1"], qq, KNOWN))


def test_effect_keeps_direction_and_significance_apart():
    from paperfactory.export.gold import answer_for as af
    w = {"entities": {}, "studies": {"S1": {"paper": "P1"}}, "facts": [
        {"id": "R1", "kind": "result", "study": "S1", "about": {"baseline": "x"}, "dataset": "d", "measure": "m",
         "value": 0.500, "spread": 0, "decimals": 3, "setting": {"tuning": "default"}},
        {"id": "R2", "kind": "result", "study": "S1", "about": {"baseline": "x"}, "dataset": "d", "measure": "m",
         "value": 0.505, "spread": 0, "decimals": 3, "setting": {"tuning": "tuned"}},
        {"id": "H1", "kind": "test", "paper": "P1", "between": ["R2", "R1"], "test": "t", "significant": False,
         "p": 0.41}]}
    q = {"id": "e", "type": "effect", "facts": ["R1", "R2", "H1"],
         "spec": {"method": "x", "by": "tuning", "base": "default"}}
    a, p = af(q, w)                         # slightly higher, not significant: both parts kept
    assert not p and a["direction"] == "higher" and a["significant"] is False and a["p"] == 0.41
    assert a["studies"][0]["direction"] == "higher" and a["studies"][0]["significant"] is False
    assert a["verdict"] == "improves"       # convenience field: the margin rule only, no test override
    a, p = af(dict(q, facts=["R1", "R2"]), w)
    assert not p and a["significant"] is None and "p" not in a
    w["facts"][1]["value"] = 0.500
    assert af(q, w)[0]["direction"] == "equal"


def test_same_paper_same_result_is_one_fact(tmp_path):
    from paperfactory.planner.tests.fixtures import trap
    props = copy.deepcopy(PROPOSALS)       # Q1's trap and Q6's conflict fact are one result once both sit in P1
    props["Q1"]["traps"].append(trap("t2", "monoT5", ["about"], kind="baseline", setting={"depth": 1000}))
    r = B.build(QUESTIONS, tmp_path, 7, FixtureProposer(props), KNOWN, workers=1)
    assert r["ok"], json.dumps(r["checks"], indent=1)
    world = json.loads((tmp_path / "world.json").read_text())
    mono = [f for f in world["facts"] if f["kind"] == "result" and f["about"] == {"baseline": "monot5"}]
    keys = [(f["study"], json.dumps(f["setting"], sort_keys=True)) for f in mono]
    assert len(keys) == len(set(keys))
    w = copy.deepcopy(world)                # the world rule: a duplicate in one paper is refused
    w["facts"].append(dict(mono[0], id="R999", role="background", questions=[]))
    assert any("the same result as" in e for e in ir.check_world(w))


def test_missing_setting_keys_are_filled(tmp_path):
    from paperfactory.planner.tests.fixtures import trap
    props = copy.deepcopy(PROPOSALS)       # a BM25 trap without a setting next to TideRank at depth 100
    props["Q1"]["traps"].append(trap("t2", "BM25", ["about"], kind="baseline", setting={}))
    r = B.build(QUESTIONS, tmp_path, 7, FixtureProposer(props), KNOWN, workers=1)
    assert r["ok"], json.dumps(r["checks"], indent=1)
    world = json.loads((tmp_path / "world.json").read_text())
    bm = [f for f in world["facts"] if f["kind"] == "result" and f["about"] == {"baseline": "bm25"}
          and f["study"] == "S1" and f["dataset"] == "harborqa"]
    assert bm and all("depth" in f["setting"] for f in bm)
    w = copy.deepcopy(world)
    next(f for f in w["facts"] if f["id"] == bm[0]["id"])["setting"] = {}
    assert any("different setting keys" in e for e in ir.check_world(w))


def test_filled_setting_avoids_a_not_reported_pair(tmp_path):
    from paperfactory.planner.tests.fixtures import trap
    props = copy.deepcopy(PROPOSALS)       # Q10 says the test split is absent; an unset PoolCut trap gets dev
    props["Q10"]["traps"].append(trap("t2", "PoolCut", ["setting.split"], dataset="FenwickNews", setting={}))
    r = B.build(QUESTIONS, tmp_path, 7, FixtureProposer(props), KNOWN, workers=1)
    assert r["ok"], json.dumps(r["checks"], indent=1)


def test_notebook_team_and_titles(tmp_path):
    r = run(tmp_path)
    assert r["ok"], json.dumps(r["checks"], indent=1)
    world = json.loads((tmp_path / "world.json").read_text())
    assert world["entities"]["marlow_lab"]["kind"] == "team"
    assert world["entities"]["marlow_run1"]["fields"]["team"] == "marlow_lab"
    plan = json.loads((tmp_path / "plans" / "P19.json").read_text())
    assert plan["team"]["name"] == "Marlow Lab" and "Marlow Lab" in plan["title"]
    names = json.loads((tmp_path / "names_added.json").read_text())["items"]
    assert any(n["name"] == "Marlow Lab" and n["kind"] == "team" for n in names)
    assert all(not p["title"].startswith("(title") and p["authors"][0] != "(to be named)"
               for p in world["papers"].values())


def test_method_and_baseline_do_not_clash():
    from paperfactory.planner.build import freeze, same_kind
    from paperfactory.planner.context import load_known
    assert same_kind("method", "baseline") and not same_kind("method", "dataset")
    frozen = [{"id": "lanterndense", "kind": "baseline", "name": "LanternDense", "aliases": [], "origin": "synthetic"}]
    pl = {"ok": True, "question": "q1", "proposal": {"entities": [{"name": "LanternDense", "kind": "method",
                                                                   "aliases": []}], "ranges": []}}
    names, _, probs = freeze([pl], load_known(), frozen, [])
    assert pl["ok"] and not probs and names[0]["kind"] == "baseline"


def test_dataset_vs_method_still_clashes():
    from paperfactory.planner.build import freeze
    from paperfactory.planner.context import load_known
    frozen = [{"id": "harborqa", "kind": "dataset", "name": "HarborQA", "aliases": [], "origin": "synthetic"}]
    pl = {"ok": True, "question": "q1", "proposal": {"entities": [{"name": "HarborQA", "kind": "method",
                                                                   "aliases": []}], "ranges": []}}
    freeze([pl], load_known(), frozen, [])
    assert not pl["ok"]
