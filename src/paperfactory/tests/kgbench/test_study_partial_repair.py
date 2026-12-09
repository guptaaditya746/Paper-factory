"""Per-operation acceptance of study repair, against the recorded Pilot B (taxonomy, round 2) failure.

Recorded (fixtures/pilot_b_taxonomy_r2/, real Haiku output): study v0 with 4 blocking issues; the repair ops of round 1
fixed all of them but also added K39 (an attributed claim) and K40 (an inferred conclusion), which the reviewer then
reported as status_unsupported:K16,K39,K40. The old loop threw the whole batch away, three rounds in a row. Only the
reviewer is replaced here by a function of the study (its reports are the recorded ones).
"""
import copy
import json
from pathlib import Path

import pytest

from paperfactory.kgbench import study as st
from paperfactory.kgbench.llm import Config, StageError

FX = Path(__file__).parent / "fixtures" / "pilot_b_taxonomy_r2"


def load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


V0, OPS = load("v0.json"), load("ops_1.json")["ops"]
PLAN = load("plan.json")["value"]
RECORDED = {i["key"]: i for i in load("v1.json")["issues"]}
OLD = {i["key"]: i for i in V0["issues"]}
K16 = next(o for o in OPS if o["item"]["id"] == "K16")["item"]["statement"]
K28 = next(o for o in OPS if o["item"]["id"] == "K28")["item"]["statement"]


def reviewer(cfg, study, plan, scope=None, stage="x"):
    """The recorded reports, as a function of the study: each issue is present unless the ops that fix it are in."""
    props = {p["id"]: p for p in study["propositions"]}
    out = []
    if props.get("K28", {}).get("statement") != K28:
        out += [OLD["contribution_absent:PaperC.conceptual"], OLD["contribution_absent:PaperC.contribution"]]
    if "K38" not in props:
        out.append(OLD["contribution_absent:PaperC.synthesis"])
    if props.get("K16", {}).get("statement") != K16:
        out.append(OLD["wrong_relation:K15,K16"])
    if "K40" in props:                      # the new overreaching conclusion
        out.append(RECORDED["status_unsupported:K16,K39,K40"])
    return [dict(i) for i in out]


@pytest.fixture
def build(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "review_study", reviewer)
    monkeypatch.setattr(st._Build, "ask_ops", lambda self, study, blocking, rnd, feedback: copy.deepcopy(OPS))
    cfg = Config(out=tmp_path / "pb", ask=lambda p: "{}", n_papers=3, repair_rounds=1)
    b = st._Build(PLAN, {}, cfg, previous=V0["study"])
    monkeypatch.setattr(b, "start", lambda: (copy.deepcopy(V0["study"]), "recorded v0"))
    return b


def test_recorded_batch_is_rejected_as_a_whole_because_of_the_new_conclusion(build):
    cur = V0["study"]
    issues = build.assess(cur)
    blocking = [i for i in issues if i["blocking"]]
    assert len(blocking) == 4
    new, cand = build.try_ops(cur, OPS, issues, "t")
    ok, why = build.accept(blocking, cand, 1, cur, st.touched_ids(cur, OPS))
    assert not ok and "status_unsupported:K16,K39,K40" in why
    assert build.caused_keys == ["status_unsupported:K16,K39,K40"]


def test_reduce_ops_reverts_only_the_new_items_the_issue_names_and_their_dependants():
    kept, rep = st.reduce_ops(V0["study"], OPS, [RECORDED["status_unsupported:K16,K39,K40"]])
    assert rep["reverted"] == ["K39", "K40"]                 # K16 existed before: its fix stays
    ids = [o["item"]["id"] for o in kept]
    assert ids == ["K16", "K28", "K35", "K36", "K37", "K38"]
    k37 = next(o for o in kept if o["item"]["id"] == "K37")["item"]
    assert k37["relations"] == [] and rep["dropped_relations"] == ["K37 -> K39"]   # relation to a reverted item goes
    assert st.reduce_ops(V0["study"], OPS, [OLD["wrong_relation:K15,K16"]]) is not None   # existing target: its op
    assert st.reduce_ops(V0["study"], OPS, [{"targets": ["K99"]}]) is None                # nothing to blame


def test_loop_keeps_the_good_ops_and_reverts_the_bad_ones(build):
    cur = build.run()
    props = {p["id"]: p for p in cur["propositions"]}
    assert "K40" not in props and "K39" not in props                                   # reverted
    assert props["K28"]["statement"] == K28 and props["K16"]["statement"] == K16 and "K38" in props   # kept
    assert not [i for i in build.versions[-1]["issues"] if i["blocking"]]
    v1 = build.versions[1]
    assert v1["accepted"] and v1["note"].startswith("partial: reverted ['K39', 'K40']")
    ops_file = json.loads((build.dir / "ops_1.json").read_text())
    assert ops_file["partial"]["accepted"] and ops_file["introduced"] == ["status_unsupported:K16,K39,K40"]
    states = {k: [e["state"] for e in v] for k, v in build.ledger.items()}
    assert states["status_unsupported:K16,K39,K40"][0] == "introduced"                 # introduced, not pre-existing
    assert "resolved" in states["contribution_absent:PaperC.conceptual"]


def test_if_the_reduced_ops_still_introduce_an_issue_the_round_is_rejected_as_before(build, monkeypatch):
    def worse(cfg, study, plan, scope=None, stage="x"):             # a kept op (K28) still draws a new report
        extra = [st.make_issue("review", "status_unsupported", ["K28"], "overreaches")] if any(
            p["id"] == "K38" for p in study["propositions"]) else []
        return reviewer(cfg, study, plan, scope, stage) + extra
    monkeypatch.setattr(st, "review_study", worse)
    with pytest.raises(StageError):
        build.run()
    assert build.versions[1]["accepted"] is False and "was not enough" in build.versions[1]["note"]


def test_reintroduced_requirement_blames_the_ops_on_that_papers_items():
    """Pilot B r3, round 3 (fixtures/pilot_b_taxonomy_r3/): ops on K15 (PaperB) and K35 (PaperC) came back with PaperC's
    requirements 'reintroduced'. Only the op on PaperC's K35 is reverted; the K15 op stays."""
    fx = Path(__file__).parent / "fixtures" / "pilot_b_taxonomy_r3"
    v2 = json.loads((fx / "v2.json").read_text())["study"]
    ops = json.loads((fx / "ops_3.json").read_text())["ops"]
    back = [i for i in json.loads((fx / "v3.json").read_text())["issues"] if i["key"].startswith("contribution_absent:PaperC.c")]
    assert len(back) == 2 and all(i.get("requirement") for i in back)
    kept, rep = st.reduce_ops(v2, ops, back)
    assert rep["reverted"] == ["K35"] and [o["item"]["id"] for o in kept] == ["K15"]


def test_malformed_relation_keys_are_rejected_as_a_bad_op_not_a_crash():
    """Pilot A r3: the repair reply wrote relations as {"kind", "to"}; dependents() then raised KeyError and killed the stage."""
    bad = {"op": "upsert", "table": "propositions", "item": {**V0["study"]["propositions"][0], "relations": [{"kind": "derivesFrom", "to": "K31"}]}}
    with pytest.raises(ValueError, match="relations must be a list"):
        st.apply_ops(V0["study"], [bad])
    assert "relations must be" in st._Build._check_ops(V0["study"], {"ops": [bad]})[0]      # sent back to Haiku with this text


def test_loop_survives_ops_that_crash_outside_the_shape_check(build, monkeypatch):
    def crash(self, cur, ops, issues, stage):
        raise KeyError("target")
    monkeypatch.setattr(st._Build, "try_ops", crash)
    with pytest.raises(StageError):          # rounds are spent and the stage fails cleanly, with a recorded version
        build.run()
    assert build.versions[1]["note"] == "ops malformed"


def test_recorded_pilot_a_repair_reply_is_sent_back_for_its_relation_keys():
    rec = json.loads((Path(__file__).parent / "fixtures" / "pilot_a_legal_r3" / "0003_study.repair.1_0.json").read_text())
    ops = json.loads(rec["reply"])["ops"]
    fails = st._Build._check_ops(V0["study"], {"ops": ops})
    assert fails and "K32" in fails[0] and "relations must be a list" in fails[0]


def test_best_is_the_latest_accepted_version_not_the_one_with_fewest_blocking_issues(build):
    """Pilot B r4: v0 had 1 blocking issue because its review missed others; v3 (after 3 accepted repairs) had 3.
    Resuming from v0 would have thrown the repairs away."""
    blocking = [st.make_issue("review", "status_unsupported", ["K01"], "x")]
    build.add_version(0, {"s": 0}, blocking[:1], True)
    build.add_version(1, {"s": 1}, blocking * 3, True)
    build.add_version(2, {"s": 2}, [], False)
    build.save()
    assert json.loads((build.dir / "best.json").read_text())["study"] == {"s": 1}


def test_relations_none_or_missing_never_crash_and_never_lose_existing_relations():
    """Pilot A r3 follow-up: an upsert with `relations` null is rejected; with the key omitted it keeps the old relations
    (a new item gets []), so dependents() always sees a list of {rel, target}."""
    study = copy.deepcopy(V0["study"])
    k = next(p for p in study["propositions"] if p["relations"])
    item = {x: y for x, y in k.items() if x != "relations"}
    with pytest.raises(ValueError, match="relations must be a list"):
        st.apply_ops(study, [{"op": "upsert", "table": "propositions", "item": {**item, "relations": None}}])
    new = st.apply_ops(study, [{"op": "upsert", "table": "propositions", "item": item}])
    assert next(p for p in new["propositions"] if p["id"] == k["id"])["relations"] == k["relations"]
    fresh = {**item, "id": "K99"}
    new = st.apply_ops(study, [{"op": "upsert", "table": "propositions", "item": fresh}])
    assert next(p for p in new["propositions"] if p["id"] == "K99")["relations"] == []
    st.dependents(new, ["K99"])                                                   # no KeyError


def _bare(table, keep):
    study = copy.deepcopy(V0["study"])
    row = next(x for x in study[table] if x.get("relations") is not None or table != "propositions")
    return study, {k: v for k, v in row.items() if k not in keep}


def test_missing_nullable_keys_are_filled_and_never_crash_later_steps():
    """Audit E3: a proposition without about/design/fidelity/attributes_to, a measurement without context, a design
    without baseline passed validation and crashed review_items, dependents or to_ttl."""
    study = copy.deepcopy(V0["study"])
    for table, keys in (("propositions", ("about", "design", "fidelity", "attributes_to", "relations")),
                        ("designs", ("baseline",)), ("measurements", ("context",))):
        for row in study[table]:
            for k in keys:
                row.pop(k, None)
    fixed = st.finalize(study, PLAN, "x")
    assert st.validate_study(fixed, PLAN) == [] or all(i["kind"] != "schema" for i in st.validate_study(fixed, PLAN))
    st.review_items(fixed, None)
    st.review_items(fixed, {fixed["propositions"][0]["id"]})
    st.dependents(fixed, [fixed["propositions"][0]["id"]])
    assert all(p["about"] is None or isinstance(p["about"], str) for p in fixed["propositions"])


def test_upsert_with_omitted_nullable_keys_keeps_the_old_values():
    study = copy.deepcopy(V0["study"])
    old = next(p for p in study["propositions"] if p["design"])
    item = {k: v for k, v in old.items() if k in ("id", "type", "statement", "paper", "scope", "status")}
    new = st.apply_ops(study, [{"op": "upsert", "table": "propositions", "item": item}])
    got = next(p for p in new["propositions"] if p["id"] == old["id"])
    assert got["design"] == old["design"] and got["relations"] == old["relations"] and got["about"] == old["about"]


def test_unhashable_relation_target_is_a_validation_issue_not_a_crash():
    study = copy.deepcopy(V0["study"])
    study["propositions"][0]["relations"] = [{"rel": "derivesFrom", "target": ["K1"]}]
    assert any(i["kind"] == "schema" for i in st.validate_study(study, PLAN))
