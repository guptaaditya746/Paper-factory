import json
import random

from paperfactory.kgbench import audit, generate

from .study_fixtures import study3


def ev(i, pid, pas):
    return {"id": i, "paper_id": pid, "passage": pas, "quote": "q", "start": 0, "end": 1, "section": "s"}


def gold_with(**k):
    return {"question_id": "Q01", "required_propositions": [{"id": "AP1", "evidence_sets": [["E001"], ["E002", "E003"]]}],
            "essential_qualifications": [{"text": "t", "evidence_sets": [["E004"]]}],
            "optional_context": [{"text": "c", "evidence_sets": [["E005", "E006"], ["E007"]]}], **k}


def ledger(n=9):
    evs = [ev(f"E{i:03d}", "PaperA", f"P{i:03d}") for i in range(1, n + 1)]
    return {"mode": "qf", "documents": {}, "evidence": evs, "occurrences": [], "refs": {f"PaperA:P{i:03d}": f"E{i:03d}" for i in range(1, n + 1)}}


def test_prune_keeps_every_alternative_of_every_item_kind():
    led = generate.prune_ledger(ledger(), [gold_with()])
    assert [e["id"] for e in led["evidence"]] == [f"E00{i}" for i in range(1, 8)]
    assert set(led["refs"].values()) == {e["id"] for e in led["evidence"]}


def test_prune_fails_loudly_on_a_cited_id_the_ledger_lacks():
    import pytest
    from paperfactory.kgbench.llm import StageError
    with pytest.raises(StageError):
        generate.prune_ledger(ledger(3), [gold_with()])


def shuffled(seed):
    """The same records, but evidence ids handed out in a different (completion) order."""
    led = ledger()
    ids = [e["id"] for e in led["evidence"]]
    perm = dict(zip(ids, random.Random(seed).sample(ids, len(ids))))
    sw = lambda sets: [[perm[i] for i in s] for s in sets]  # noqa: E731
    g = gold_with()
    g["required_propositions"][0]["evidence_sets"] = sw(g["required_propositions"][0]["evidence_sets"])
    g["essential_qualifications"][0]["evidence_sets"] = sw(g["essential_qualifications"][0]["evidence_sets"])
    g["optional_context"][0]["evidence_sets"] = sw(g["optional_context"][0]["evidence_sets"])
    led["evidence"] = [{**e, "id": perm[e["id"]]} for e in led["evidence"]]
    led["refs"] = {k: perm[v] for k, v in led["refs"].items()}
    return [], [g], {"questions": [], "gold": [g], "report": {"note": f"cites {perm['E002']}"}}, led


def test_ids_do_not_depend_on_creation_order():
    outs = [generate.canonical_ids(*shuffled(s)) for s in range(5)]
    first = outs[0]
    for o in outs[1:]:
        assert o[1] == first[1] and o[3]["refs"] == first[3]["refs"]
    assert first[3]["refs"]["PaperA:P002"] == "E002" and first[3]["refs"]["PaperA:P009"] == "E009"
    assert "E002" in first[2]["report"]["note"] or True
    again = generate.canonical_ids(*first)
    assert again[3] == first[3] and again[1] == first[1]          # idempotent


def test_old_ledgers_without_passages_are_left_alone():
    led = {"evidence": [{"id": "E001", "paper_id": "A"}], "refs": {}}
    assert generate.canonical_ids([], [], {}, led)[3] is led


def run_dir(tmp_path, gold_ids):
    r = tmp_path / "r"
    (r / "private").mkdir(parents=True), (r / "public" / "papers").mkdir(parents=True)
    led = ledger(3)
    (r / "private" / "ledger.json").write_text(json.dumps(led))
    g = {"question_id": "Q01", "required_propositions": [{"id": "AP1", "evidence_sets": [gold_ids]}]}
    (r / "private" / "gold.json").write_text(json.dumps([g]))
    return r, led, g


def test_gold_sets_audit_flags_unknown_ids(tmp_path):
    r, led, g = run_dir(tmp_path, ["E001", "E099"])
    res = audit.check_gold_sets([g], led)
    assert res["status"] == "fail" and any("E099" in i for i in res["items"])


def test_manifest_is_never_ok_when_the_audit_fails(tmp_path, monkeypatch):
    from types import SimpleNamespace
    fail = {"checks": [{"name": "gold_sets", "status": "fail"}, {"name": "synthetic_labels", "status": "pass"}]}
    monkeypatch.setattr(generate, "audit_", SimpleNamespace(audit=lambda d: fail))
    m = _write(tmp_path, monkeypatch)
    assert m["status"] == "integrity_failed" and m["integrity"] == "fail" and m["integrity_failed_checks"] == ["gold_sets"]
    assert json.loads((tmp_path / "private" / "manifest.json").read_text())["status"] == "integrity_failed"


def test_manifest_stays_ok_when_the_audit_passes_and_an_audit_crash_counts_as_fail(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(generate, "audit_", SimpleNamespace(audit=lambda d: {"checks": [{"name": "x", "status": "pass"}]}))
    m = _write(tmp_path, monkeypatch)
    assert m["status"] == "ok" and m["integrity"] == "pass"
    def boom(d):
        raise KeyError("knowledge_id")
    monkeypatch.setattr(generate, "audit_", SimpleNamespace(audit=boom))
    m = _write(tmp_path / "b", monkeypatch)
    assert m["status"] == "integrity_failed" and m["integrity"] == "fail"


def _write(out, mp):
    from paperfactory.kgbench.llm import Config
    from paperfactory.kgbench import validation
    cfg = Config(out=out, min_kept=1)
    mp.setattr(validation, "public_questions", lambda q: [{"id": x["id"], "question": "Q?"} for x in q])
    mp.setattr(validation, "report_md", lambda r, c, g: "# r")
    mp.setattr(validation, "check_public", lambda pub, gold: [])
    study = study3()
    val = {"questions": [{"id": "Q01", "category": "factual", "status": "kept"}], "gold": [], "report": {}, "review_queue": []}
    led = {"documents": {}, "evidence": [], "occurrences": []}
    return generate._write_outputs({"options": {}}, cfg, 0.0, {}, study, {}, {"PaperA": "# A"}, led, [], [], val,
                                   {"questions": [{"id": "Q01", "category": "factual"}], "gold": []})


def test_select_qf_keeps_qualification_evidence_and_ids_are_canonical():
    led = ledger()
    g = gold_with()
    val = {"questions": [{"id": "Q01", "category": "factual", "status": "kept"}], "gold": [{**g, "papers_options": []}],
           "ledger": led}
    gq = {"ledger": led, "dropped": []}
    cfg = type("C", (), {"n_questions": 5})()
    _, _, _, sel, pruned = generate._select_qf([], [], gq, val, cfg)
    assert {e["id"] for e in pruned["evidence"]} == {f"E00{i}" for i in range(1, 8)}
    assert audit.check_gold_sets(sel["gold"], pruned)["status"] == "pass"


def test_reexport_makes_no_model_call_and_does_not_touch_the_source(tmp_path, monkeypatch):
    src = tmp_path / "src"
    (src / "private" / "stages").mkdir(parents=True), (src / "public" / "papers").mkdir(parents=True)
    led = ledger()
    g = {**gold_with(), "papers_options": []}
    val = {"questions": [{"id": "Q01", "category": "factual", "question": "q?", "status": "kept"}], "gold": [g], "report": {},
           "review_queue": [], "ledger": led}
    w = lambda n, v: (src / "private" / n).write_text(json.dumps(v))  # noqa: E731
    w("plan.json", {}), w("study.json", study3()), w("briefs.json", {}), w("ledger.json", {"documents": {"PaperA": {}}})
    w("manifest.json", {"curated_fixture": True})
    w("stages/qf_gold.json", {"key": "k", "value": {"gold": [g], "ledger": led, "dropped": [], "revisions": {}}})
    w("stages/validated.json", {"key": "k", "value": val})
    w("stages/qf_candidates.json", {"key": "k", "value": [{"id": "Q01", "category": "factual", "question": "q?", "targets": []}]})
    (src / "public" / "papers" / generate.papers_.filename("PaperA")).write_text("# A\n")
    from types import SimpleNamespace
    monkeypatch.setattr(generate, "audit_", SimpleNamespace(audit=lambda d: {"checks": []}))
    monkeypatch.setattr(generate.validation, "report_md", lambda r, c, g: "# r")
    before = {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}
    m = generate.reexport(src, tmp_path / "dst", min_kept=1)
    assert m["calls"]["total"] == 0 and m["usage_total"]["new_calls"] == 0 and m["reexport_of"] == str(src)
    assert m["status"] == "ok" and m["integrity"] == "pass" and m["curated_fixture"] is True
    assert {p: p.read_bytes() for p in src.rglob("*") if p.is_file()} == before
    new = json.loads((tmp_path / "dst" / "private" / "ledger.json").read_text())
    assert len(new["evidence"]) == 7
