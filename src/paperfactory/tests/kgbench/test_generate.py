import json

import pytest

from paperfactory.kgbench import annotations, benchmark, generate, papers, validation
from paperfactory.kgbench.llm import Config, StageError

from .study_fixtures import Router, bad_reviewer, plan3, raw3, study3

IDEA = {"text": "an idea", "options": {"citation_errors": 0}}


def fake_modules(monkeypatch, calls, fail_at=None):
    """Replace every non-study stage with a tiny fake; `fail_at` names the function that raises."""
    def stage(name, mod, attr, fn):
        def wrapper(*a, **k):
            calls.append(name)
            if fail_at == name:
                raise StageError(name, "boom")
            return fn(*a, **k)
        monkeypatch.setattr(mod, attr, wrapper, raising=False)

    stage("briefs", papers, "build_briefs", lambda s, o: {"PaperA": {"o": o}})
    stage("papers", papers, "generate_papers", lambda b, s, c, previous=None: {"PaperA": "# A\ntext"})
    monkeypatch.setattr(papers, "filename", lambda pid: "paper_a.md", raising=False)
    stage("ledger", annotations, "annotate",
          lambda p, s, b, c, repair=True: (p, {"documents": {}, "evidence": [],
                                                "occurrences": [{"occurrence": "PaperA:K01", "verified": True}]}))
    monkeypatch.setattr(annotations, "check_ledger", lambda led, p: [], raising=False)
    stage("candidates", benchmark, "generate_questions",
          lambda p, l, s, pl, o, c: [{"id": "Q01", "category": "factual", "question": "q?", "targets": []}])
    stage("gold", benchmark, "generate_gold", lambda c, p, l, cfg: [{"question_id": "Q01"}])
    stage("validated", validation, "validate_benchmark",
          lambda p, c, g, l, cfg: {"questions": [{"id": "Q01", "category": "factual", "status": "kept"}, {"id": "Q02", "status": "rejected",
                                                                                    "reasons": ["blind_disagrees: twice"]}],
                                   "gold": g, "report": {"kept": 1}, "review_queue": []})
    stage("select", benchmark, "select", lambda q, g, n: ([q[0]], g))
    monkeypatch.setattr(validation, "public_questions", lambda q: [{"id": x["id"], "question": "Q?"} for x in q], raising=False)
    monkeypatch.setattr(validation, "report_md", lambda r, c, g: "# report", raising=False)


def cfg_for(tmp_path):
    ask = Router(plan=plan3(), knowledge=raw3(), review={"issues": []})
    return Config(out=tmp_path / "collection_001", ask=ask, n_papers=3, min_kept=1), ask


def test_success_writes_outputs_and_manifest(tmp_path, monkeypatch):
    calls: list = []
    fake_modules(monkeypatch, calls)
    cfg, _ = cfg_for(tmp_path)
    m = generate.generate_collection(IDEA, cfg)
    out = cfg.out
    assert m["status"] == "ok" and calls == ["briefs", "papers", "ledger", "candidates", "gold", "validated", "select"]
    assert (out / "public" / "papers" / "paper_a.md").exists()
    assert json.loads((out / "public" / "questions.json").read_text()) == [{"id": "Q01", "question": "Q?"}]
    for f in ("plan.json", "study.json", "study.ttl", "briefs.json", "ledger.json", "gold.json", "validation.json",
              "validation.md", "review_queue.json", "manifest.json"):
        assert (out / "private" / f).exists(), f
    man = json.loads((out / "private" / "manifest.json").read_text())
    assert man["options"] == {"citation_errors": 0} and man["model"] == cfg.model and "plan_study" in man["prompts"]
    assert man["counts"]["questions_kept"] == 1 and man["counts"]["questions_rejected_by_reason"] == {"blind_disagrees": 1}
    assert man["counts"]["occurrences_verified"] == 1 and man["counts"]["links_by_kind"]["extends"] == 1
    assert "study" in man["usage_by_stage"] and "plan" in man["seconds_by_stage"]
    assert json.loads((out / "private" / "study.json").read_text()) == study3()


def test_too_few_kept_questions_is_reported_not_hidden(tmp_path, monkeypatch):
    fake_modules(monkeypatch, [])
    cfg, _ = cfg_for(tmp_path)
    cfg.min_kept = 8
    assert generate.generate_collection(IDEA, cfg)["status"] == "insufficient_questions"


def test_options_reach_the_stage_functions(tmp_path, monkeypatch):
    seen = {}
    fake_modules(monkeypatch, [])
    monkeypatch.setattr(papers, "build_briefs", lambda s, o: seen.setdefault("briefs", o) and {"PaperA": {}})
    monkeypatch.setattr(benchmark, "generate_questions",
                        lambda p, l, s, pl, o, c: seen.setdefault("questions", o) and [])
    monkeypatch.setattr(benchmark, "generate_gold", lambda *a: [])
    monkeypatch.setattr(validation, "validate_benchmark",
                        lambda *a: {"questions": [], "gold": [], "report": {}, "review_queue": []})
    monkeypatch.setattr(benchmark, "select", lambda q, g, n: ([], []))
    cfg, _ = cfg_for(tmp_path)
    generate.generate_collection({"text": "x", "options": {"focus": "f"}}, cfg)
    assert seen == {"briefs": {"focus": "f"}, "questions": {"focus": "f"}}


@pytest.mark.parametrize("fail_at", ["papers", "ledger", "gold"])
def test_failure_writes_failed_manifest_and_reraises(tmp_path, monkeypatch, fail_at):
    calls: list = []
    fake_modules(monkeypatch, calls, fail_at=fail_at)
    cfg, _ = cfg_for(tmp_path)
    with pytest.raises(StageError):
        generate.generate_collection(IDEA, cfg)
    man = json.loads((cfg.out / "private" / "manifest.json").read_text())
    assert man["status"] == "failed" and man["failed_stage"] == fail_at and "boom" in man["error"]
    assert "plan" in man["artifacts"] and "study" in man["artifacts"] and fail_at not in man["artifacts"]
    assert man["artifacts"]["study_repair"] == "private/study_repair/"
    assert man["events"] and man["usage_by_stage"]["study"]["calls"] >= 2 and (cfg.out / "private" / "calls_log.json").exists()
    assert not (cfg.out / "public" / "questions.json").exists()


def test_study_failure_saves_repair_artifacts_and_names_the_stage(tmp_path, monkeypatch):
    fake_modules(monkeypatch, [])
    raw = raw3()
    raw["propositions"][2]["statement"] = "BAD"
    noop = {"ops": [{"op": "upsert", "table": "propositions", "item": {**raw["propositions"][0], "statement": "x"}}]}
    ask = Router(plan=plan3(), knowledge=raw, review=bad_reviewer, repair=noop)
    cfg = Config(out=tmp_path / "collection_001", ask=ask, n_papers=3, repair_rounds=1, retries=0)
    with pytest.raises(StageError):
        generate.generate_collection(IDEA, cfg)
    man = json.loads((cfg.out / "private" / "manifest.json").read_text())
    assert man["failed_stage"] == "study"
    assert (cfg.out / "private" / "study_repair" / "best.json").exists()


def test_rerun_reuses_cached_stages_and_recomputes_when_inputs_change(tmp_path, monkeypatch):
    calls: list = []
    fake_modules(monkeypatch, calls)
    cfg, ask = cfg_for(tmp_path)
    generate.generate_collection(IDEA, cfg)
    n_first = len(calls)
    cfg2 = Config(out=cfg.out, ask=ask, n_papers=3)
    generate.generate_collection(IDEA, cfg2)
    assert len(calls) == n_first                                  # everything reused
    generate.generate_collection({**IDEA, "options": {"focus": "new"}}, Config(out=cfg.out, ask=ask, n_papers=3))
    assert len(calls) > n_first                                   # options changed the study inputs and below


def test_main_parses_options(tmp_path, monkeypatch, capsys):
    got = {}
    monkeypatch.setattr(generate, "generate_collection",
                        lambda idea, cfg, question_first=False: got.update(idea=idea, cfg=cfg, qf=question_first) or {"status": "ok", "seconds": 0, "calls": {},
                                                                             "usage_by_stage": {}, "counts": {}, "reuse": []})
    monkeypatch.setattr("sys.argv", ["g", "--idea", "x", "--options", '{"citation_errors": 2}', "--out",
                                     str(tmp_path / "o"), "--papers", "2", "--questions", "5", "--candidates", "9", "--budgets", '{"blind": 1000}'])
    monkeypatch.setattr(generate, "Config", lambda **kw: Config(ask=lambda p: "{}", **kw))
    generate.main()
    assert got["idea"] == {"text": "x", "options": {"citation_errors": 2}}
    assert (got["cfg"].n_papers, got["cfg"].n_questions, got["cfg"].n_candidates) == (2, 5, 9)
    assert got["cfg"].budgets == {"blind": 1000}
    assert got["qf"] is True                                     # question-first is the default
    monkeypatch.setattr("sys.argv", ["g", "--idea", "x", "--out", str(tmp_path / "p"), "--ledger-questions"])
    generate.main()
    assert got["qf"] is False


def test_manifest_records_code_version():
    v = generate.code_version()
    assert len(v["source_sha256"]) == 16 and v["source_files"] > 20 and set(v) >= {"git_describe", "git_commit", "git_dirty"}
    assert v["source_sha256"] == generate.code_version()["source_sha256"]


def test_question_first_run_checks_the_papers_then_asks_questions_from_them(tmp_path, monkeypatch):
    calls: list = []
    fake_modules(monkeypatch, calls)
    monkeypatch.setattr(benchmark, "generate_questions_qf",
                        lambda p, s, pl, o, c: calls.append("qf_candidates") or [{"id": "Q01", "category": "factual",
                                                                                   "question": "q?", "targets": []}])
    monkeypatch.setattr(benchmark, "generate_gold_qf",
                        lambda c, p, s, cfg: calls.append("qf_gold") or {"gold": [{"question_id": "Q01", "required_propositions": []}],
                                                                         "ledger": {"documents": {}, "evidence": [], "refs": {}, "occurrences": []},
                                                                         "revisions": {}, "dropped": []})
    cfg, _ = cfg_for(tmp_path)
    m = generate.generate_collection(IDEA, cfg, question_first=True)
    assert m["status"] == "ok"
    assert calls == ["briefs", "papers", "ledger", "qf_candidates", "qf_gold", "validated", "select"]
    assert (cfg.out / "private" / "integrity_ledger.json").exists()      # the integrity ledger is kept besides the qf one
