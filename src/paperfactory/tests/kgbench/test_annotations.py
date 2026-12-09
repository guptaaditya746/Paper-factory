"""annotations.py: verify / support / classify / local repair routing and the ledger (mocked LLM, no network)."""
import copy

import pytest

from paperfactory.kgbench import annotations as A
from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import Config, StageError, sha
from paperfactory.tests.kgbench import v2_studies as S
from paperfactory.tests.kgbench.ann_fakes import Fake, docs_for

DOC = ("# T\n\n## Intro\n\nWe study retrieval quality in depth.\n\n## Results\n\n"
       "| System | Score |\n|---|---|\n| A | 0.61 |\n\nA scored 0.61 here.\n")


def test_section_of():
    assert A.section_of(DOC, DOC.index("| A |")) == "Results" and A.section_of(DOC, 0) == ""


def run(tmp_path, study, fake, docs=None, repair=True, rounds=2, retries=1):
    cfg = Config(out=tmp_path, ask=fake, workers=1, retries=retries, paper_repair_rounds=rounds)
    docs = docs or docs_for(study)
    return A.annotate(docs, study, P.build_briefs(study, {}), cfg, repair), cfg, docs


def occ(ledger, label):
    return next(o for o in ledger["occurrences"] if o["occurrence"] == label)


def swap(old, new):
    return lambda b: b["text"].replace(old, new)


# ---------------------------------------------------------------- tests

def test_ledger_keeps_original_and_attribution_separately(tmp_path):
    study = S.experimental()
    fake = Fake(study)
    (papers, ledger), cfg, docs = run(tmp_path, study, fake)
    assert papers == docs and A.check_ledger(ledger, papers) == [] and ledger["problems"] == {}
    a, b = occ(ledger, "PaperA:K05"), occ(ledger, "PaperB:K12")
    assert (a["role"], b["role"]) == ("original", "attribution")
    assert (a["required"], b["required"]) == (True, True)
    assert not any(o["occurrence"] == "PaperA:K07" for o in ledger["occurrences"])     # optional: not judged, not recorded
    assert b["about"] == "K05" and b["attributes_to"] == "PaperA" and b["planned_fidelity"] == "accurate"
    ev = {e["id"]: e for e in ledger["evidence"]}
    assert ev[a["evidence_sets"][0][0]]["paper_id"] == "PaperA" and ev[b["evidence_sets"][0][0]]["paper_id"] == "PaperB"
    assert ev[a["evidence_sets"][0][0]]["passage"].startswith("P") and ev["E001"]["doc_version"]
    assert a["state"] == b["state"] == "verified" and b["published_fidelity"]["original_sets"] == [a["sufficient_sets"][0]]
    assert len({o["occurrence"] for o in ledger["occurrences"]}) == len(ledger["occurrences"]) == 6
    assert set(fake.efforts) == {"low"} and ledger["documents"]["PaperA"]["file"] == "public/papers/paper_a.md"
    assert not fake.prompts["repair"]


def test_attribution_check_receives_cited_papers_sufficient_passages_and_is_independent(tmp_path):
    study = S.experimental()
    fake = Fake(study)
    run(tmp_path, study, fake)
    b_support = next(p for p in fake.prompts["support"] if "earlier trial suggested" in p)
    assert '"original"' in b_support and "Better root oxygenation explains the gain." in b_support
    assert "intended" not in b_support.split("Items:")[1]          # the checker never sees the plan
    assert not any('"original"' in p for p in fake.prompts["support"] if "The earlier trial" not in p)
    assert "intended" in fake.prompts["verify"][0]


def test_partial_support_never_becomes_sufficient(tmp_path):
    study = S.experimental()
    fake = Fake(study)
    fake.est[("PaperA:K07", 0)] = "partly"                    # optional: never judged, never recorded, no repair
    (papers, ledger), _, _ = run(tmp_path, study, fake)
    assert not any(o["occurrence"] == "PaperA:K07" for o in ledger["occurrences"])
    assert not fake.prompts["repair"] and all(o["verified"] for o in ledger["occurrences"])
    fake = Fake(study)
    fake.est[("PaperA:K05", 0)] = "partly"                    # required: partial support is a material problem
    with pytest.raises(StageError):
        run(tmp_path / "b", study, fake, rounds=1)
    assert len(fake.prompts["repair"]) == 1


def test_joint_multi_passage_and_alternative_sets(tmp_path):
    study = S.experimental()
    fake = Fake(study)
    d = docs_for(study)
    s03 = "Drip irrigation raised yield by 1.2 t/ha at Site Alpha."
    fake.sets["PaperA:K03"] = [[s03, "At Site Beta the gain was only 0.6 t/ha."], [s03]]
    fake.est[("PaperA:K03", 1)] = "no"
    (papers, ledger), _, _ = run(tmp_path, study, fake, docs=d)
    o = occ(ledger, "PaperA:K03")
    assert len(o["evidence_sets"]) == 2 and len(o["evidence_sets"][0]) == 2 and len(o["evidence_sets"][1]) == 1
    assert o["sufficient_sets"] == [o["evidence_sets"][0]] and o["verified"]
    assert [c["establishes"] for c in o["support"]] == ["yes", "no"]
    fake2 = Fake(study)
    fake2.sets["PaperA:K03"] = [[s03], ["At Site Beta the gain was only 0.6 t/ha."]]
    (_, ledger2), _, _ = run(tmp_path / "b", study, fake2, docs=d)
    assert len(occ(ledger2, "PaperA:K03")["sufficient_sets"]) == 2        # two alternatives, both sufficient
    assert A.check_ledger(ledger2, papers) == []


def test_fidelity_mismatch_routes_to_local_repair_and_reverification(tmp_path):
    study = S.experimental()
    fake = Fake(study)
    fake.fid_fn = lambda lab, prompt: "overstated" if lab.endswith("K13") and "ALWAYS" in prompt else (
        "accurate" if lab.endswith("K13") else fake.plans[lab]["planned_fidelity"])

    def rewrite(b):
        fake.sets["PaperB:K13"] = [["The earlier trial showed that drip irrigation ALWAYS raises yield."]]
        return b["text"].replace("always raises", "ALWAYS raises")
    fake.rewrite = rewrite
    (papers, ledger), cfg, _ = run(tmp_path, study, fake)
    assert len(fake.prompts["repair"]) == 1
    sent = fake.prompts["repair"][0]
    assert "reads as accurate but must be overstated" in sent and "Do not correct" in sent   # problem and instruction
    assert "Drip irrigation raised yield by 1.2 t/ha at Site Alpha." not in sent.split("Knowledge:")[0]  # not the whole paper
    k13 = occ(ledger, "PaperB:K13")
    assert k13["published_fidelity"]["verdict"] == "overstated" and k13["verified"]
    assert ledger["repairs"][0]["result"] == "accepted" and ledger["repairs"][0]["paper_id"] == "PaperB"
    assert "ALWAYS" in papers["PaperB"] and A.check_ledger(ledger, papers) == []


def test_fidelity_mismatch_without_repair_raises(tmp_path):
    study = S.overstated()
    fake = Fake(study)
    fake.fid["PaperD:K35"] = "accurate"
    with pytest.raises(StageError) as e:
        run(tmp_path, study, fake, repair=False)
    assert "fidelity" in e.value.details["problems"][0] and not fake.prompts["repair"]
    assert A.check_ledger(e.value.details["ledger"], e.value.details["papers"]) == []


def test_contradicted_required_original_fails_the_stage_when_repair_fixes_nothing(tmp_path):
    study = S.conceptual()
    fake = Fake(study)
    fake.status["PaperC:K21"] = "contradicted"
    with pytest.raises(StageError) as e:
        run(tmp_path, study, fake)
    assert "changed" in e.value.details["problems"][0] and "PaperC" in e.value.details["problems"][0]
    assert len(fake.prompts["repair"]) == 1       # an unchanged rewrite is "no usable edit": the round ends, removal is refused


def test_repair_is_bounded_and_a_fruitless_rewrite_is_rejected(tmp_path):
    study = S.conceptual()
    fake = Fake(study)
    fake.status["PaperC:K21"] = "partial"                           # required, never fixed
    fake.rewrite = lambda b: b["text"] + " More words."
    with pytest.raises(StageError) as e:
        run(tmp_path, study, fake, rounds=2)
    assert len(fake.prompts["repair"]) == 2
    reps = e.value.details["ledger"]["repairs"]
    assert [r["result"].split(":")[0] for r in reps if r["paper_id"] == "PaperC"] == ["rejected"] * 3   # 2 rounds + removal
    assert e.value.details["papers"]["PaperC"] == docs_for(study)["PaperC"]       # the failed rewrite was not kept


def test_the_cited_original_of_an_attribution_is_required():
    study = S.experimental()
    req = {o["occurrence"]: o["required"] for o in A.planned_occurrences(study, "PaperA")}
    assert req["PaperA:K05"] and req["PaperA:K03"]            # K12 is about K05, K13 about K03
    assert not req["PaperA:K07"] and not req["PaperA:K06"]


def test_a_previous_claim_still_present_keeps_its_reported_spans(tmp_path):
    doc = "# T\n\n## Body\n\nFirst sentence here. Second sentence here.\n\nOther paragraph stays.\n"
    ps = P.passages(doc)
    prev = [{"key": "claim:PaperA:1", "label": "new_commitment", "claim": "c", "spans": []}]
    reply = '{"previous": [{"n": 1, "still_present": true, "passages": ["%s"]}], "claims": []}' % ps[1]["id"]
    cfg = Config(out=tmp_path, ask=lambda p: reply, retries=0)
    claims, present = A.classify_claims("PaperA", doc, [], [], cfg, [0], focus={ps[0]["block"]}, previous=prev)
    assert claims == [] and present["claim:PaperA:1"] == (True, [(ps[1]["start"], ps[1]["end"])])
    cfg = Config(out=tmp_path / "b", ask=lambda p: '{"previous": [{"n": 1, "still_present": false}], "claims": []}', retries=0)
    assert A.classify_claims("PaperA", doc, [], [], cfg, [0], focus={ps[0]["block"]}, previous=prev)[1]["claim:PaperA:1"][0] is False


def test_cited_paper_is_final_before_citer_is_checked(tmp_path):
    study = S.conceptual()
    fake = Fake(study)
    run(tmp_path, study, fake)
    first_verify = fake.prompts["verify"][0]
    assert "PaperC:" in first_verify and "PaperD:" not in first_verify


# ---------------------------------------------------------------- check_ledger

@pytest.fixture
def good(tmp_path):
    study = S.experimental()
    (papers, ledger), _, _ = run(tmp_path, study, Fake(study))
    assert A.check_ledger(ledger, papers) == []
    return papers, ledger


def test_check_ledger_offset_and_quote_errors(good):
    papers, ledger = good
    bad = copy.deepcopy(ledger)
    bad["evidence"][0]["start"] += 1
    assert any("!= quote" in f for f in A.check_ledger(bad, papers))
    bad = copy.deepcopy(ledger)
    bad["evidence"][0]["quote"] += "x"
    assert any("!= quote" in f for f in A.check_ledger(bad, papers))


def test_check_ledger_hash_errors(good):
    papers, ledger = good
    bad = copy.deepcopy(ledger)
    bad["documents"]["PaperA"]["sha256"] = sha("other")
    assert any("PaperA: document changed" in f for f in A.check_ledger(bad, papers))
    edited = dict(papers, PaperA=papers["PaperA"] + " ")
    assert any("sha256" in f for f in A.check_ledger(ledger, edited))
    bad = copy.deepcopy(ledger)
    bad["evidence"][0]["sha256"] = "0" * 64
    assert any("E001: sha256" in f for f in A.check_ledger(bad, papers))


def test_check_ledger_ids_sets_and_verified_rule(good):
    papers, ledger = good
    bad = copy.deepcopy(ledger)
    o = occ(bad, "PaperA:K03")
    o["evidence_sets"][0].append("E999")
    assert any("unknown evidence id E999" in f for f in A.check_ledger(bad, papers))
    bad = copy.deepcopy(ledger)
    a = occ(bad, "PaperA:K03")
    a["evidence_sets"][0] = occ(bad, "PaperB:K12")["evidence_sets"][0]
    assert any("belongs to PaperB" in f for f in A.check_ledger(bad, papers))
    bad = copy.deepcopy(ledger)
    occ(bad, "PaperA:K03")["sufficient_sets"] = [["E001", "E002"]]
    assert any("not a subset" in f for f in A.check_ledger(bad, papers))
    bad = copy.deepcopy(ledger)
    occ(bad, "PaperA:K03")["verified"] = False
    assert any("verified is False" in f for f in A.check_ledger(bad, papers))
    bad = copy.deepcopy(ledger)
    occ(bad, "PaperB:K13")["published_fidelity"]["verdict"] = "accurate"
    assert any("verified is True" in f for f in A.check_ledger(bad, papers))
    bad = copy.deepcopy(ledger)
    bad["occurrences"].append(copy.deepcopy(bad["occurrences"][0]))
    assert any("repeated" in f for f in A.check_ledger(bad, papers))
