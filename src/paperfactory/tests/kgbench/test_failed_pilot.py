"""Regression tests built from the preserved failed v1 pilot (fixtures/failed_pilot_001, never modified).

The pilot died because (1) the repair prompt cut the previous reply, so repairs rebuilt most of the study,
(2) the reviewer kept raising new issues on unchanged text, (3) the study had to fit a fixed scientific shape.
"""
import copy
import json
from pathlib import Path

import pytest

from paperfactory.kgbench import llm, study as st
from paperfactory.kgbench.llm import Config, StageError

from .study_fixtures import Router, plan3, pick, raw3, section, taxonomy_plan, taxonomy_raw

PILOT = Path(__file__).parent / "fixtures" / "failed_pilot_001"


def pilot_replies() -> list[str]:
    return [json.loads(line)["reply"] for line in (PILOT / "calls.jsonl").read_text().splitlines()]


def unfence(text: str) -> dict:
    return llm.parse_json(text)


def test_fixture_is_the_13_call_pilot():
    r = pilot_replies()
    assert len(r) == 13 and all(len(r[i]) > 20_000 for i in (1, 3, 5, 7, 9, 11))
    assert (PILOT / "idea.json").exists() and (PILOT / "stages" / "plan.json").exists()


# ---------------------------------------------------------------- (a) the truncation mechanism is fixed

def test_repair_text_carries_the_whole_pilot_reply(tmp_path):
    big = pilot_replies()[11]                                      # 21,937 chars, the last knowledge reply
    assert len(big) > 21_000
    seen = []

    def ask(p):
        seen.append(p)
        return big if len(seen) == 1 else '{"ok": 1}'

    cfg = Config(out=tmp_path / "c", ask=ask, retries=1)
    llm.ask_json(cfg, "study.generate", "generate_knowledge", lambda o: ["missing propositions"] if "ok" not in o else [],
                 plan={}, options={}, **st.vocab_values())
    repair = seen[1]
    assert big in repair                                           # not a character cut
    assert "K37" in repair and '"results"' in repair               # the tail of the reply (K37, the results) is there
    long_synth = json.dumps({"p": ["w" * 50] * 520})
    assert len(long_synth) > 25_000
    seen.clear()
    llm.ask_json(Config(out=tmp_path / "d", ask=lambda p: (seen.append(p), long_synth if len(seen) == 1 else "{}")[1],
                        retries=1), "s", "plan_study", lambda o: [] if o == {} else ["again"],
                 idea="x", options={}, n_papers="3", **st.vocab_values())
    assert long_synth in seen[1]


# ---------------------------------------------------------------- (b) pilot knowledge converted to v2

TYPE_MAP = {"ResearchMotivation": "Motivation", "ExperimentalCondition": "Method"}
STATUS_MAP = {"tested": "established", "uncertain": "open"}
REL_MAP = {"investigates": "tests"}
LINK_MAP = {"extends": "extends", "synthesises": "synthesises", "replicates": "replicates", "critiques": "critiques",
            "competes": "disputes", "cites": "compares"}


def convert_v1(raw: dict, plan1: dict) -> tuple[dict, dict]:
    """v1 knowledge (experiments, results, v1 vocabulary) + v1 plan -> (v2 raw knowledge, v2 plan)."""
    ent = lambda i: "N" + i[1:]  # noqa: E731
    entities = [{**e, "id": ent(e["id"])} for e in raw["entities"]]
    designs = [{"id": x["id"], "paper": x["paper"], "kind": "experiment",
                "description": x["description"] + " Conditions: " + "; ".join(x["conditions"]) + ".",
                "entities": [ent(i) for i in x["systems"] + x["collections"] + [x["metric"]]], "baseline": None}
               for x in raw["experiments"]]
    props = []
    for p in raw["propositions"]:
        q = {k: v for k, v in p.items() if k != "experiment"}
        q.update(design=p["experiment"], type=TYPE_MAP.get(p["type"], p["type"]),
                 status=STATUS_MAP.get(p["status"], p["status"]),
                 relations=[{"rel": REL_MAP.get(r["rel"], r["rel"]), "target": r["target"]} for r in p["relations"]])
        props.append(q)
    meas = [{"id": r["id"], "design": r["experiment"], "subject": ent(r["system"]), "context": ent(r["collection"]),
             "condition": r["condition"], "measure": ent(r["metric"]), "value": r["value"]} for r in raw["results"]]
    papers = [{"id": p["id"], "title": p["title"], "year": p["year"], "role": p["kind"],
               "contribution": p["contribution"], "method": "experiment",
               "promises": [{"kind": "measured", "what": "results of its experiments"}]} for p in plan1["papers"]]
    links = [{"from": r["from"], "to": r["to"], "kind": LINK_MAP[r["kind"]], "note": ""} for r in plan1["relations"]]
    plan2 = {"problem": plan1["problem"], "approach": "experimental", "concepts": plan1["concepts"], "papers": papers,
             "links": links, "question_opportunities": plan1["question_opportunities"]}
    return {"entities": entities, "designs": designs, "propositions": props, "measurements": meas}, plan2


@pytest.fixture(scope="module")
def pilot_v2():
    raw1 = unfence(pilot_replies()[11])
    plan1 = json.loads((PILOT / "stages" / "plan.json").read_text())
    raw, plan = convert_v1(raw1, plan1)
    assert st.check_plan(plan, 3) == []
    return raw, plan, st.finalize(raw, plan, "collection_001")


def test_converted_pilot_gets_no_v1_shape_complaints(pilot_v2):
    _raw, plan, study = pilot_v2
    issues = st.validate_study(study, plan)
    text = " ".join(i["detail"].lower() for i in issues)
    for old in ("hypothes", "limitation", "fidelity", "at most one", "need at least"):
        assert old not in text, text
    assert not [i for i in issues if i["kind"] in ("vocab", "schema")], issues
    assert sum(p["type"] == "Hypothesis" for p in study["propositions"]) == 6 and study["derived"] == []


def test_ops_leave_untouched_pilot_propositions_identical(pilot_v2):
    _raw, _plan, study = pilot_v2
    ops = [{"op": "upsert", "table": "propositions", "item": {**pick(study, "K05"), "statement": "Revised statement."}},
           {"op": "remove", "table": "propositions", "id": "K09"},
           {"op": "set_contribution", "paper": "PaperB", "text": "Varies evidence position at fixed length."}]
    new = st.apply_ops(study, ops)
    old = {p["id"]: p for p in study["propositions"]}
    gone = {"K09"}
    changed_rel = {k for k, p in old.items() if any(r["target"] in gone for r in p["relations"])}
    same = [k for k in old if k not in {"K05", "K09"} | changed_rel]
    got = {p["id"]: p for p in new["propositions"]}
    assert len(same) >= 30 and all(got[k] == old[k] for k in same)
    assert got["K05"]["statement"] == "Revised statement." and "K09" not in got
    for k in changed_rel:
        assert {**got[k], "relations": None} == {**old[k], "relations": None}
    assert new["entities"] == study["entities"] and new["measurements"] == study["measurements"]
    assert new["papers"][1]["contribution"].startswith("Varies") and new["papers"][0] == study["papers"][0]
    assert study == st.finalize(_raw, _plan, "collection_001")           # the input study was not touched


# ---------------------------------------------------------------- (c) the moving-goalpost reviewer

def goalpost_run(tmp_path, replies, repair_rounds=3):
    """Mock build: the reviewer follows a script of issue targets, one list per review call."""
    script = iter(replies)
    reviews = lambda p: {"issues": [{"kind": "conflict_unexplained", "targets": [t], "detail": f"{t} again"}  # noqa: E731
                                    for t in next(script)]}
    rev = []

    def repair(p):
        study = section(p, "STUDY", "ISSUES")
        issues = section(p, "ISSUES", "DEPENDENTS")
        rev.append([i["key"] for i in issues])
        ops = [{"op": "upsert", "table": "propositions",
                "item": {**pick(study, t), "statement": f"revised {len(rev)} {t}"}}
               for i in issues for t in i["targets"] if t.startswith("K")]
        return {"ops": ops}

    ask = Router(knowledge=raw3(), review=reviews, repair=repair)
    cfg = Config(out=tmp_path / "collection_001", ask=ask, n_papers=3, retries=0, repair_rounds=repair_rounds)
    return cfg, ask, rev


def test_goalpost_reviewer_terminates_and_never_accepts_a_reintroduction(tmp_path):
    # v0: K02. r1 fixes it. Final full review: new issue K05 on unchanged text. r2 fixes K05 but brings K02 back
    # (rejected). r3 fixes K05 (accepted). Final review: new issue K13, no rounds left -> fallback removes K13.
    cfg, ask, rev = goalpost_run(tmp_path, [["K02"], [], ["K05"], ["K02"], [], ["K13"], []])
    s = st.build_study(plan3(), {}, cfg)
    assert ask.n("repair") == 3 == cfg.repair_rounds                          # bounded
    assert "K13" not in {p["id"] for p in s["propositions"]}                  # removal fallback
    assert pick(s, "K02")["statement"].startswith("revised 1") and pick(s, "K05")["statement"].startswith("revised 3")
    d = cfg.out / "private" / "study_repair"
    v = {n: json.loads((d / f"v{n}.json").read_text()) for n in range(5)}
    assert [v[n]["accepted"] for n in range(4)] == [True, True, False, True]
    assert "conflict_unexplained:K02" in {i["key"] for i in v[2]["issues"]}   # the rejected version reintroduced K02
    assert "conflict_unexplained:K02" not in {i["key"] for i in v[3]["issues"]}
    assert "fallback" in v[4]["note"] and v[4]["accepted"]
    ledger = json.loads((d / "issues.json").read_text())
    assert [h["state"] for h in ledger["conflict_unexplained:K02"]] == ["open", "resolved", "reintroduced"]
    assert ledger["conflict_unexplained:K02"][-1]["accepted"] is False
    assert [json.loads((d / f"ops_{n}.json").read_text())["round"] for n in (1, 2, 3)] == [1, 2, 3]
    assert json.loads((d / "best.json").read_text())["version"] == 4


def test_goalpost_reviewer_fails_with_artifacts_when_nothing_is_removable(tmp_path):
    # the late goalpost lands on K07, PaperB's only claim about PaperA: removing it breaks a Python rule
    cfg, ask, rev = goalpost_run(tmp_path, [["K02"], [], ["K07"], ["K07"], ["K07"]], repair_rounds=2)
    with pytest.raises(StageError) as e:
        st.build_study(plan3(), {}, cfg)
    assert e.value.stage == "study" and ask.n("repair") == 2
    d = cfg.out / "private" / "study_repair"
    assert {p.name for p in d.iterdir()} >= {"v0.json", "v1.json", "issues.json", "ops_1.json", "best.json"}
    assert json.loads((d / "best.json").read_text())["study"]["id"] == "collection_001"


def test_goalpost_loop_is_bounded_even_if_every_round_adds_a_new_issue(tmp_path):
    n = iter(range(100))
    ask_cfg, ask, _ = goalpost_run(tmp_path, [])
    ids = ["K01", "K03", "K04", "K05", "K06", "K08", "K09", "K10"]
    ask.h["review"] = lambda p: {"issues": [{"kind": "wrong_relation", "targets": [ids[next(n) % len(ids)]],
                                             "detail": "new"}]}
    with pytest.raises(StageError):
        st.build_study(plan3(), {}, ask_cfg)
    assert ask.n("repair") <= ask_cfg.repair_rounds and ask.n("review") <= 2 + 2 * ask_cfg.repair_rounds + 1


# ---------------------------------------------------------------- (d) a conceptual study fits without any scientific shape

def test_conceptual_taxonomy_study_passes_validation_and_build(tmp_path):
    plan = taxonomy_plan()
    assert st.check_plan(plan, 2) == []
    ask = Router(knowledge=taxonomy_raw(), review={"issues": []})
    cfg = Config(out=tmp_path / "collection_001", ask=ask, n_papers=2, retries=0)
    s = st.build_study(plan, {}, cfg)
    assert st.validate_study(s, plan) == []
    assert s["designs"] == [] and s["measurements"] == [] and s["derived"] == []
    assert not [p for p in s["propositions"] if p["type"] in ("Hypothesis", "Limitation")]
    assert {p["fidelity"] for p in s["propositions"] if p["type"] == "AttributedClaim"} == {"accurate"}
    assert ask.n("repair") == 0 and ask.n("review") == 1
    ttl = st.to_ttl(s)
    assert ttl == st.to_ttl(copy.deepcopy(s)) and "Definition" in ttl
