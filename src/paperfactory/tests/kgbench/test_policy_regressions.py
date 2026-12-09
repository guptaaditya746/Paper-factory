"""Regression tests for the content policy and the failure boundaries, built on the real pilot artifacts
(fixtures/pilot_a_legal, fixtures/pilot_b_taxonomy; round 1, plans without promises). Everything is mocked."""
import copy
import json
import re
from pathlib import Path

import pytest

from paperfactory.kgbench import annotations as A
from paperfactory.kgbench import benchmark as B
from paperfactory.kgbench import papers as P
from paperfactory.kgbench import study as st
from paperfactory.kgbench import validation as V
from paperfactory.kgbench.llm import Config, StageError
from paperfactory.tests.kgbench import v2_studies as S
from paperfactory.tests.kgbench.ann_fakes import Fake, docs_for
from paperfactory.tests.kgbench.bench_fixtures import EXP_LEDGER, EXP_PAPERS, reply
from paperfactory.tests.kgbench.test_papers import paper_md

FIX = Path(__file__).parent / "fixtures"
S1 = "The two alternative taxonomies, alternative taxonomy 1 and alternative taxonomy 2, were applied in this study in place of the reference taxonomy's categories and rules."
S2 = "The shared ambiguous query set is the single body of material on which all three taxonomies were applied."


def pilot(name: str) -> dict:
    return {k: json.loads((FIX / name / f"{k}.json").read_text()) for k in ("plan", "study", "briefs", "papers")}


@pytest.fixture(scope="module")
def pa():
    return pilot("pilot_a_legal")


@pytest.fixture(scope="module")
def pb():
    return pilot("pilot_b_taxonomy")


def run(tmp_path, p, fake, rounds=2, retries=1, repair=True):
    """annotate all papers of a pilot with the mocked Haiku."""
    cfg = Config(out=tmp_path, ask=fake, workers=1, retries=retries, paper_repair_rounds=rounds)
    return A.annotate(p["papers"], p["study"], p["briefs"], cfg, repair), cfg


def ann(tmp_path, study, fake, **kw):
    """annotate a small fixture study (one paragraph per statement)."""
    cfg = Config(out=tmp_path, ask=fake, workers=1, **kw)
    return A.annotate(docs_for(study), study, P.build_briefs(study, {}), cfg, True)


def fuzzy(p) -> Fake:
    f = Fake(p["study"])
    f.fuzzy = True
    return f


def sentences(doc: str, need: int = 3):
    """Sentences of a middle paragraph of a pilot paper (a block with several sentences, no digits)."""
    ps = P.passages(doc)
    by: dict = {}
    for x in ps:
        by.setdefault(x["block"], []).append(x)
    for bl in P.blocks(doc)[8:]:
        xs = by.get(bl["id"], [])
        if bl["kind"] == "text" and len(xs) >= need and not any(re.search(r"\d|Paper|[“\"]", x["text"]) for x in xs):
            return [x["text"] for x in xs], bl["id"]
    raise AssertionError("no suitable paragraph")


def remove_sentence(text_to_drop):
    return lambda b: b["text"].replace(text_to_drop, "").replace("  ", " ").strip()


def occ(ledger, label):
    return next(o for o in ledger["occurrences"] if o["occurrence"] == label)


# ---------------------------------------------------------------- a-d: the content policy

def test_a_elaboration_survives(tmp_path, pa):
    fake = fuzzy(pa)                                   # classify returns no claims: elaboration is not reported
    papers, ledger = run(tmp_path, pa, fake)[0]
    assert ledger["problems"] == {} and papers == pa["papers"]
    assert not fake.prompts["repair"] and len(fake.prompts["classify"]) == 3
    assert A.check_ledger(ledger, papers) == []


def test_b_invented_finding_goes_to_local_repair_and_removal_is_accepted(tmp_path, pa):
    sents, bid = sentences(pa["papers"]["PaperB"])
    invented = sents[1]
    fake = fuzzy(pa)
    fake.claims["PaperB"] = [{"quote": invented, "label": "new_commitment", "claim": "an invented subgroup finding"}]
    fake.rewrite = remove_sentence(invented)
    (papers, ledger), _ = run(tmp_path, pa, fake)
    assert len(fake.prompts["repair"]) == 1
    sent = fake.prompts["repair"][0].split("\nBlocks:\n")[1].split("\n\nKnowledge:")[0]
    assert [b["id"] for b in json.JSONDecoder().raw_decode(sent)[0]] == [bid]       # only the target block
    assert "new_commitment: an invented subgroup finding" in sent
    other = next(x for x in P.passages(pa["papers"]["PaperB"]) if x["block"] != bid and len(x["text"]) > 80)
    assert other["text"] not in sent
    assert invented not in papers["PaperB"] and sents[0] in papers["PaperB"] and ledger["problems"] == {}
    assert ledger["repairs"][0]["result"] == "accepted"
    assert papers["PaperA"] == pa["papers"]["PaperA"]


def contradiction_fake(pb, quotes):
    fake = fuzzy(pb)
    fake.claims["PaperB"] = [{"quote": quotes, "label": "contradiction", "claim": "the paper says two things about the taxonomies",
                              "conflicts_with": "the other sentence"}]
    return fake


def test_c_self_contradiction_is_repaired_locally_then_removed_if_the_rewrite_fails(tmp_path, pb):
    assert S1 in pb["papers"]["PaperB"] and S2 in pb["papers"]["PaperB"]
    fake = contradiction_fake(pb, [S1, S2])               # the rewrite changes nothing
    (papers, ledger), _ = run(tmp_path, pb, fake)
    sent = fake.prompts["repair"][0].split("\nBlocks:\n")[1].split("\n\nKnowledge:")[0]
    ids = [b["id"] for b in json.JSONDecoder().raw_decode(sent)[0]]
    assert len(ids) == 2 and len(fake.prompts["repair"]) == 1                 # both blocks; an unchanged rewrite ends the round
    assert "contradiction: the paper says two things" in sent
    assert S1 not in papers["PaperB"] and S2 not in papers["PaperB"] and ledger["problems"] == {}
    assert [r["round"] for r in ledger["repairs"]] == [1, "remove"] and ledger["repairs"][-1]["result"] == "accepted"


def test_c_unresolvable_contradiction_raises_and_names_it(tmp_path, pb):
    doc = pb["papers"]["PaperB"]
    whole = [x["text"] for x in P.passages(doc) if x["block"] == next(
        x2["block"] for x2 in P.passages(doc) if x2["text"] == S1)]                # every sentence of S1's paragraph
    fake = contradiction_fake(pb, whole + [S2])                                      # removal would empty the paragraph
    with pytest.raises(StageError) as e:
        run(tmp_path, pb, fake)
    assert e.value.stage == "ledger" and "contradiction: the paper says two things" in e.value.details["problems"][0]
    assert len(fake.prompts["repair"]) == 1 and e.value.details["ledger"]["repairs"][-1]["round"] == "remove"
    assert e.value.details["papers"]["PaperB"] == doc


def test_d_intentional_disagreement_is_verified_and_not_repaired(tmp_path):
    study = S.overstated()
    fake = Fake(study)                                                  # published as planned: overstated
    papers, ledger = ann(tmp_path, study, fake)
    o = occ(ledger, "PaperD:K35")
    assert o["planned_fidelity"] == "overstated" and o["published_fidelity"]["verdict"] == "overstated"
    assert o["verified"] and o["state"] == "verified" and o["required"]
    assert not fake.prompts["repair"] and ledger["problems"] == {}


# ---------------------------------------------------------------- e-g: the study contract and leaks

def with_promises(study, kinds):
    s = copy.deepcopy(study)
    for p in s["papers"]:
        p["promises"] = [{"kind": kinds[p["id"]], "what": "its content"}]
    return s


def test_e_promised_measurements_are_enforced(pa):
    s = with_promises(pa["study"], {"PaperA": "conceptual", "PaperB": "measured", "PaperC": "measured"})
    issues = st.validate_study(s)
    assert {(i["kind"], tuple(i["targets"])) for i in issues} == {("contract", ("PaperB",)), ("contract", ("PaperC",))}
    assert "promises 'measured'" in issues[0]["detail"]
    assert st.validate_study(pa["study"]) == []                         # no promises: no contract check


def test_f_conceptual_and_qualitative_papers_pass_without_numbers():
    c = S.conceptual()
    assert c["measurements"] == [] and st.validate_study(c) == []
    assert all(r["met"] for p in c["papers"] for r in st.contract(c, p["id"])["promises"])
    q = copy.deepcopy(c)
    q["papers"][0]["promises"] = [{"kind": "qualitative", "what": "observed cases"}]
    q["designs"] = [{"id": "X1", "paper": "PaperC", "kind": "case study", "description": "Three cities.", "entities": [],
                     "baseline": None}]
    q["propositions"] += [S.prop("K25", "Observation", "Two cities mix paving and planting.", "PaperC", design="X1"),
                          S.prop("K26", "Interpretation", "Mixed spaces resist one category.", "PaperC", "inferred")]
    assert st.validate_study(q) == [] and q["measurements"] == []
    assert {"K25", "K26"} <= set(st.contract(q, "PaperC")["required"])
    q["propositions"] = [p for p in q["propositions"] if p["id"] != "K25"]
    assert [i["kind"] for i in st.validate_study(q)] == ["contract"]


def test_g_internal_ids_in_printed_text_are_reported(pb):
    issues = [i for i in st.validate_study(pb["study"]) if i["kind"] == "leak"]
    assert {t for i in issues for t in i["targets"]} == {"N2", "V1", "V2", "X2", "X3"}
    assert all("PaperA" in i["detail"] for i in issues)
    assert not [i for i in st.validate_study(pb["study"]) if i["kind"] != "leak"]


# ---------------------------------------------------------------- h-j: passages, failure boundaries

def test_h_no_invented_quotes(tmp_path, pa, pb):
    for p in (pa, pb):
        for doc in p["papers"].values():
            ps = P.passages(doc)
            assert ps and all(doc[x["start"]:x["end"]] == x["text"] for x in ps)
    (papers, ledger), _ = run(tmp_path, pa, fuzzy(pa))
    for e in ledger["evidence"]:
        assert papers[e["paper_id"]][e["start"]:e["end"]] == e["quote"] and e["passage"]


def test_h_unknown_passage_id_rejects_only_that_item(tmp_path, pa):
    doc = pa["papers"]["PaperA"]
    planned = A.planned_occurrences(pa["study"], "PaperA")[:3]
    ps = P.passages(doc)
    items = [{"occurrence": o["occurrence"], "status": "full", "published_meaning": "m", "evidence_sets": [[ps[i]["id"]]]}
             for i, o in enumerate(planned)]
    items[1]["evidence_sets"] = [["P999"]]
    cfg = Config(out=tmp_path, ask=lambda p: json.dumps({"occurrences": items}), retries=0)
    ver, bad = A._verify("PaperA", doc, planned, cfg)
    assert set(ver) == {planned[0]["occurrence"], planned[2]["occurrence"]}
    assert list(bad) == [planned[1]["occurrence"]] and "not in the paper" in bad[planned[1]["occurrence"]][0]
    assert ver[planned[0]["occurrence"]]["sets"] == [[(ps[0]["start"], ps[0]["end"])]]


def test_i_one_malformed_support_item_is_reported_and_blocks_only_a_required_occurrence(tmp_path, pa):
    last = json.loads((FIX / "pilot_a_legal" / "support_PaperC_last_attempt.json").read_text())
    k31 = next(x for x in json.loads(last["reply"])["items"] if x["occurrence"] == "PaperC:K31")
    assert len(k31["sets"]) == 2                                   # the pilot reply: 2 sets, 1 was sent
    fake = fuzzy(pa)
    fake.support_hook = lambda lab, r: k31 if lab == "PaperC:K31" else r
    cfg = Config(out=tmp_path, ask=fake, workers=1, retries=1, paper_repair_rounds=2)
    with pytest.raises(StageError):                                # a required occurrence without a valid judgement
        A.annotate(pa["papers"], pa["study"], pa["briefs"], cfg, True)
    assert any(e["event"] == "items_rejected" and "PaperC:K31" in str(e["items"]) for e in cfg.events)
    assert not fake.prompts["repair"]                              # not repairable by editing the paper


def test_i_required_occurrence_with_a_malformed_verify_item_gets_a_local_second_call(tmp_path, pa):
    target = "PaperB:K21"
    assert next(o for o in A.planned_occurrences(pa["study"], "PaperB") if o["occurrence"] == target)["required"]
    fake = fuzzy(pa)

    def hook(lab, item, prompt):
        return {**item, "status": "bogus"} if lab == target and prompt.count('"occurrence": "Paper') > 1 else item
    fake.verify_hook = hook
    (papers, ledger), _ = run(tmp_path, pa, fake, retries=0)
    last = next(p for p in fake.prompts["verify"] if p.count('"occurrence": "Paper') == 1)
    assert f'"occurrence": "{target}"' in last
    assert occ(ledger, target)["verified"] and ledger["problems"] == {}


def test_j_optional_missing_is_not_judged_required_missing_is_repaired(tmp_path):
    study = S.experimental()
    fake = Fake(study)
    fake.status["PaperA:K07"] = "missing"                                  # optional hypothesis, not cited
    _, ledger = ann(tmp_path, study, fake)
    assert not any(o["occurrence"] == "PaperA:K07" for o in ledger["occurrences"])
    assert not fake.prompts["repair"] and ledger["problems"] == {}
    fake = Fake(study)
    fake.status["PaperA:K03"] = "missing"                                  # required result
    with pytest.raises(StageError):
        ann(tmp_path / "b", study, fake, paper_repair_rounds=1)
    assert len(fake.prompts["repair"]) == 1 and "A required statement is missing" in fake.prompts["repair"][0]


# ---------------------------------------------------------------- k-l: acceptance and classify items

def test_k_repair_that_resolves_two_problems_but_adds_one_is_rejected(tmp_path, pa):
    sents, bid = sentences(pa["papers"]["PaperB"], 4)
    one, two, new = sents[1], sents[2], "A freshly invented comparison with unseen systems appears here."
    fake = fuzzy(pa)
    fake.claims["PaperB"] = [{"quote": one, "label": "new_commitment", "claim": "claim one"},
                             {"quote": two, "label": "new_commitment", "claim": "claim two"},
                             {"quote": new, "label": "new_commitment", "claim": "claim three"}]
    fake.rewrite = lambda b: b["text"].replace(one, "").replace(two, new)
    (papers, ledger), _ = run(tmp_path, pa, fake, rounds=1)
    assert any(str(r["round"]).startswith("1") and r["result"].startswith("rejected: it introduced new problems")
               for r in ledger["repairs"])    # round 1 may first record "1-partial"
    assert new not in papers["PaperB"] and ledger["repairs"][-1]["round"] == "remove"      # only the fallback resolved it


def test_k_accept_rule_unit():
    w = A._Paper.accept
    cur = {"problems": {"a": {}, "b": {}}}
    assert w(None, cur, {"problems": {}}) == ""
    assert "new problems" in w(None, cur, {"problems": {"c": {"text": "x"}}})
    assert "no targeted problem" in w(None, cur, {"problems": {"a": {}, "b": {}}})


def test_l_malformed_classify_item_is_not_silently_dropped(tmp_path, pa):
    sents, bid = sentences(pa["papers"]["PaperB"])
    fake = fuzzy(pa)
    fake.claims["PaperB"] = [{"quote": sents[1], "label": "new_commitment", "claim": sents[1], "bad_ids": True}]
    fake.rewrite = remove_sentence(sents[1])
    (papers, ledger), _ = run(tmp_path, pa, fake)
    assert len(fake.prompts["repair"]) == 1 and sents[1] not in papers["PaperB"]      # located by word overlap, repaired
    fake = fuzzy(pa)                                                                  # not locatable: blocks the paper
    fake.claims["PaperB"] = [{"quote": sents[1], "label": "new_commitment", "claim": "zzzz qqqq xxxx", "bad_ids": True}]
    with pytest.raises(StageError) as e:
        run(tmp_path / "b", pa, fake)
    assert "unlocated" in e.value.details["problems"][0] and not fake.prompts["repair"]
    claims, _ = A.classify_claims("PaperB", pa["papers"]["PaperB"], [], [], Config(out=tmp_path / "c", ask=fake, retries=0), [0])
    assert [c["label"] for c in claims] == ["new_commitment"] and claims[0]["spans"] == []


# ---------------------------------------------------------------- m: questions and gold

def test_m_one_malformed_candidate_does_not_drop_the_others(tmp_path):
    good = {"category": "scope_limitations", "question": "Which kinds of feedstock does the first trial leave open?",
            "targets": ["PaperA:K03"]}
    items = [{"category": "factual"}, "not even an object", good]
    cfg = Config(out=tmp_path, ask=lambda p: reply({"candidates": items}), retries=0)
    qs = B.generate_questions(EXP_PAPERS, EXP_LEDGER, None, None, {}, cfg)
    assert [q["question"] for q in qs] == [good["question"]]
    rejected = next(r for r in cfg.log if r["stage"] == "questions.filter")["rejected"]
    assert len(rejected) == 2 and any(e["event"] == "items_rejected" for e in cfg.events)


def test_m_unsupported_gold_is_excluded_individually_with_a_reason(tmp_path):
    qs = [{"id": "Q01", "category": "scope_limitations", "question": "q1", "targets": ["PaperA:K03"]},
          {"id": "Q02", "category": "scope_limitations", "question": "q2", "targets": ["PaperA:K02"]}]
    ok = {"question_id": "Q01", "reference_answer": "a", "qualifications": [], "unjustified_conclusions": [],
          "required_propositions": [{"id": "AP1", "meaning": "m", "evidence_sets": [["E003"]]}]}
    bad = {**ok, "question_id": "Q02", "required_propositions": [{"id": "AP1", "meaning": "m", "evidence_sets": [["E006"]]}]}
    by = {"Q01": ok, "Q02": bad}
    ask = lambda p: reply({"gold": [by[i] for i in re.findall(r'"question_id": "(Q\d+)"', p)]})  # noqa: E731
    cfg = Config(out=tmp_path, ask=ask, retries=0, workers=1)
    got = B.generate_gold(qs, EXP_PAPERS, EXP_LEDGER, cfg)
    assert [g["question_id"] for g in got] == ["Q01"]
    drop = next(r for r in cfg.log if r["stage"] == "gold.dropped")
    assert drop["question"] == "Q02" and any("E006" in f for f in drop["fails"])


def test_m_public_questions_have_no_category_and_select_caps_factual():
    qs = [{"id": f"Q{i:02d}", "category": "factual" if i < 8 else "synthesis", "question": f"q{i}", "status": "kept",
           "flags": []} for i in range(1, 12)]
    assert all(set(x) == {"id", "question"} for x in V.public_questions(qs))
    gold = [{"question_id": q["id"], "papers_options": [["PaperA"]]} for q in qs]
    picked, _ = B.select(qs, gold, 10)
    assert sum(q["category"] == "factual" for q in picked) == 2 and len(picked) < 10


# ---------------------------------------------------------------- n: migration and reuse

def test_n_migrate_plan_strips_title_prefix_and_adds_promises_in_one_call(tmp_path, pa):
    plan = pa["plan"]
    calls = []

    def ask(prompt):
        calls.append(prompt)
        return json.dumps({"papers": [{"id": p["id"], "promises": [{"kind": "conceptual", "what": "an argument"}]}
                                      for p in plan["papers"]]})
    cfg = Config(out=tmp_path, ask=ask, retries=0)
    new, notes = st.migrate_plan(plan, cfg)
    assert len(calls) == 1
    assert all(not p["title"].lower().startswith("working title") for p in new["papers"])
    assert plan["papers"][0]["title"].startswith("Working title:")             # the input is untouched
    assert st.check_plan(new, 3) == [] and any("promises added" in n for n in notes)
    assert [p["contribution"] for p in new["papers"]] == [p["contribution"] for p in plan["papers"]]
    again, _ = st.migrate_plan(new, cfg)
    assert len(calls) == 1 and again == new                                      # nothing left to migrate: no call


def writer_for(briefs, log):
    def ask(prompt, effort=None):
        pid = "PaperB" if '"id": "PaperB"' in prompt else "PaperA"
        log.append(pid)
        return paper_md(briefs[pid], "Drip irrigation raised yield by 1.2 t/ha at Site Alpha, a clay field.")
    return ask


def test_n_generate_papers_reuses_unchanged_papers_and_rerenders_tables_for_label_changes(tmp_path):
    study = S.experimental()
    briefs = P.build_briefs(study, {})
    log: list = []
    cfg = Config(out=tmp_path, ask=writer_for(briefs, log), workers=1)
    first = P.generate_papers(briefs, study, cfg)
    assert log == ["PaperA", "PaperB"]
    prev = {"briefs": briefs, "papers": first}
    again = P.generate_papers(briefs, study, cfg, previous=prev)
    assert again == first and log == ["PaperA", "PaperB"]                        # no call
    assert [e["reason"] for e in cfg.events if e["event"] == "reused"] == ["brief unchanged"] * 2
    renamed = copy.deepcopy(study)
    renamed["entities"][0]["name"] = "Drip system"
    new_briefs = P.build_briefs(renamed, {})
    assert P.presentation_only(briefs["PaperA"], new_briefs["PaperA"])
    third = P.generate_papers(new_briefs, renamed, cfg, previous=prev)
    assert log == ["PaperA", "PaperB"] and "Drip system" in third["PaperA"] and "| Drip irrigation" not in third["PaperA"]
    assert third["PaperB"] == first["PaperB"]
    changed = copy.deepcopy(study)
    changed["propositions"][2]["statement"] = "Drip irrigation raised yield by 1.1 t/ha at Site Alpha."
    P.generate_papers(P.build_briefs(changed, {}), changed, cfg, previous=prev)
    assert log == ["PaperA", "PaperB", "PaperA", "PaperB"]                       # knowledge changed: written again
