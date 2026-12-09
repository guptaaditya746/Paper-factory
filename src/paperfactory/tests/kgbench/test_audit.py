"""audit.py: deterministic release audit on a tiny synthetic run folder (no model calls)."""
import json

from paperfactory.kgbench import audit as A
from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import sha

MD = ("# Title\n\n## Abstract\n\nFirst sentence is here. Second sentence follows it closely.\n\n"
      "## References\n\nNo earlier papers are cited in this paper.\n")
MD = P._finalize(MD, {}) if False else MD.rstrip() + "\n\n" + P.NOTICE + "\n"
GOLD_TEXT = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu"


def make(tmp_path):
    run = tmp_path / "run"
    (run / "public" / "papers").mkdir(parents=True)
    (run / "private").mkdir()
    (run / "public" / "papers" / "paper_a.md").write_text(MD)
    (run / "public" / "README.md").write_text("# Synthetic collection\n\nAll synthetic.\n")
    (run / "public" / "questions.json").write_text(json.dumps([{"id": "Q01", "question": "What is the first sentence?"}]))
    ps = P.passages(MD)
    p = next(x for x in ps if x["text"].startswith("First"))
    ev = {"id": "E001", "paper_id": "PaperA", "passage": p["id"], "doc_version": P.doc_version(MD), "section": "Abstract",
          "quote": p["text"], "start": p["start"], "end": p["end"], "sha256": sha(MD)}
    ledger = {"documents": {"PaperA": {"file": "public/papers/paper_a.md", "sha256": sha(MD), "version": P.doc_version(MD)}},
              "evidence": [ev], "occurrences": []}
    gold = [{"question_id": "Q01", "category": "conceptual", "reference_answer": GOLD_TEXT,
             "required_propositions": [{"id": "AP1", "meaning": "m", "evidence_sets": [["E001"]]}]}]
    man = {"model": "claude-haiku-5-5", "prompts": {"a": "1"}, "usage_total": {"in": 1}, "documents": {"PaperA": sha(MD)}}
    val = {"questions": [{"id": "Q01", "status": "kept"}, {"id": "Q02", "status": "rejected", "reasons": ["x"]}], "gold": []}
    for n, o in dict(ledger=ledger, gold=gold, manifest=man, validated=val, review_queue=[], idea={}, plan={}, study={},
                     briefs={}, validation={}).items():
        (run / "private" / f"{n}.json").write_text(json.dumps(o))
    return run


def status(res):
    return {c["name"]: c["status"] for c in res["checks"]}


def test_clean_run_passes(tmp_path):
    r = A.audit(make(tmp_path))
    assert all(v == "pass" for v in status(r).values()), r
    assert r["kind"] == "automatic" and r["passed"]


def test_public_leaks(tmp_path):
    run = make(tmp_path)
    (run / "public" / "README.md").write_text("Synthetic. See AP1 and E001; " + GOLD_TEXT)
    (run / "public" / "gold.json").write_text("[]")
    c = A.audit(run)["checks"][0]
    assert c["status"] == "fail"
    text = "\n".join(c["items"])
    assert "AP1" in text and "E001" in text and "gold.json" in text and "substring" in text


def test_missing_private(tmp_path):
    run = make(tmp_path)
    (run / "private" / "study.json").unlink()
    c = A.audit(run)["checks"][1]
    assert c["status"] == "fail" and "study" in c["items"][0]


def test_ledger_span_and_hash(tmp_path):
    run = make(tmp_path)
    (run / "public" / "papers" / "paper_a.md").write_text(MD.replace("First", "Zeroth"))
    c = A.audit(run)["checks"][2]
    assert c["status"] == "fail" and any("sha256" in i for i in c["items"])


def test_gold_sets(tmp_path):
    run = make(tmp_path)
    g = json.loads((run / "private" / "gold.json").read_text())
    g[0]["required_propositions"][0]["evidence_sets"] = [["E999"], []]
    (run / "private" / "gold.json").write_text(json.dumps(g))
    c = A.audit(run)["checks"][3]
    assert c["status"] == "fail" and len(c["items"]) >= 2


def test_synthetic_and_fake_ids(tmp_path):
    run = make(tmp_path)
    f = run / "public" / "papers" / "paper_a.md"
    f.write_text(MD.replace("References", "References\n\nSmith (2020) doi:10.1234/abcd.5678"))
    assert A.audit(run)["checks"][4]["status"] == "fail"
    f.write_text("# T\n\nbody\n")
    assert any("notice" in i for i in A.audit(run)["checks"][4]["items"])


def test_release_rules(tmp_path):
    run = make(tmp_path)
    (run / "private" / "review_queue.json").write_text(json.dumps([{"question_id": "Q01"}]))
    (run / "private" / "gold.json").write_text("[]")
    items = A.audit(run)["checks"][5]["items"]
    assert any("without gold" in i for i in items) and any("review_queue but released" in i for i in items)


def test_citation_integrity(tmp_path):
    run = make(tmp_path)
    study = {"papers": [{"id": "PaperA", "title": "Title", "year": 2019, "cites": []},
                        {"id": "PaperB", "title": "A Later Paper", "year": 2021, "cites": ["PaperA"]}], "links": []}
    (run / "private" / "study.json").write_text(json.dumps(study))
    assert A.audit(run)["checks"][6]["status"] == "pass"
    f = run / "public" / "papers" / "paper_a.md"
    f.write_text(MD.replace("No earlier papers", "A Later Paper (2021) and"))
    c = A.audit(run)["checks"][6]
    assert c["name"] == "citation_integrity" and c["status"] == "fail" and "later paper" in c["items"][0]


def test_paper_integrity_gate_fails_on_an_open_material_defect_and_only_notes_minor_ones(tmp_path):
    run = make(tmp_path)
    c = A.audit(run)["checks"][7]
    assert c["name"] == "paper_integrity" and c["status"] == "pass" and "not checked" in c["notes"][0]
    f = run / "private" / "integrity.json"
    f.write_text(json.dumps({"PaperA": {"remaining": [], "minor": ["PaperA.i2"]}, "PaperB": {"remaining": []}}))
    c = A.audit(run)["checks"][7]
    assert c["status"] == "pass" and "1 minor issues recorded and accepted" in c["notes"][0]
    f.write_text(json.dumps({"PaperA": {"remaining": ["PaperA.c1"], "minor": []}}))
    r = A.audit(run)
    assert r["checks"][7]["items"] == ["PaperA: unresolved material defect PaperA.c1"] and r["passed"] is False
