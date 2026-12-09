"""generate_collection: the five stages wired with the REAL world and integrity stages (mocked Haiku); the writer, the
question stages and validation are replaced by tiny fakes. Failure reporting, resume and options."""
import json

import pytest

from paperfactory.kgbench import benchmark, generate, papers, validation
from paperfactory.kgbench.llm import Config, StageError

from .study_fixtures import Router, raw3, review_reply, study3

IDEA = {"text": "an idea", "options": {"citation_errors": 0}}
DOC = "# A\n\nSome text.\n"


def fake_rest(monkeypatch, calls, fail_at=None, check_ok=True):
    def stage(name, mod, attr, fn):
        def wrapper(*a, **k):
            calls.append(name)
            if fail_at == name:
                raise StageError(name, "boom")
            return fn(*a, **k)
        monkeypatch.setattr(mod, attr, wrapper, raising=False)

    stage("briefs", papers, "build_briefs", lambda s, o: {p["id"]: {"paper": p, "tables": [], "cites": [], "options": o} for p in s["papers"]})
    stage("papers", papers, "generate_papers", lambda b, s, c, previous=None: {pid: DOC for pid in b})
    monkeypatch.setattr(papers, "check_paper", lambda md, b, s: [])
    monkeypatch.setattr(papers, "filename", lambda pid: f"{pid.lower()}.md", raising=False)
    stage("qf_candidates", benchmark, "generate_questions_qf",
          lambda p, s, o, c: [{"id": "Q01", "category": "factual", "question": "q?", "targets": []}])
    stage("qf_gold", benchmark, "generate_gold_qf",
          lambda c, p, s, cfg: {"gold": [{"question_id": "Q01", "required_propositions": []}], "revisions": {}, "dropped": [],
                                "ledger": {"documents": {}, "evidence": [], "refs": {}, "occurrences": []}})
    stage("validated", validation, "validate_benchmark",
          lambda p, c, g, l, cfg: {"questions": [{"id": "Q01", "category": "factual", "status": "kept"},
                                                 {"id": "Q02", "status": "rejected", "reasons": ["blind_disagrees: twice"]}],
                                   "gold": g, "report": {"kept": 1}, "review_queue": []})
    monkeypatch.setattr(benchmark, "select", lambda q, g, n: ([q[0]], g))
    monkeypatch.setattr(validation, "public_questions", lambda q: [{"id": x["id"], "question": "Q?"} for x in q], raising=False)
    monkeypatch.setattr(validation, "report_md", lambda r, c, g: "# report", raising=False)
    monkeypatch.setattr(validation, "check_public", lambda pub, gold: [], raising=False)


def cfg_for(tmp_path, **handlers):
    ask = Router(**{"world": raw3(), "review": {"issues": []}, "check": {"issues": []}, **handlers})
    return Config(out=tmp_path / "collection_001", ask=ask, n_papers=3, min_kept=1, workers=1), ask


def test_success_runs_five_stages_and_writes_outputs(tmp_path, monkeypatch):
    calls: list = []
    fake_rest(monkeypatch, calls)
    cfg, ask = cfg_for(tmp_path)
    m = generate.generate_collection(IDEA, cfg)
    assert m["status"] == "ok" and calls == ["briefs", "papers", "qf_candidates", "qf_gold", "validated"]
    assert (ask.n("world"), ask.n("review"), ask.n("check"), ask.n("repair"), ask.n("paragraphs")) == (1, 1, 3, 0, 0)
    out = cfg.out / "private"
    for f in ("study.json", "study.ttl", "briefs.json", "ledger.json", "gold.json", "validation.json", "review_queue.json",
              "manifest.json", "world_review.json", "integrity.json"):
        assert (out / f).exists(), f
    assert not (out / "plan.json").exists()
    assert json.loads((out / "study.json").read_text()) == study3()
    man = json.loads((out / "manifest.json").read_text())
    assert man["counts"]["world_review_issues"] == 0 and man["counts"]["integrity"]["issues_found"] == 0
    assert man["counts"]["questions_rejected_by_reason"] == {"blind_disagrees": 1} and man["code_version"]["source_sha256"]
    assert {"world", "integrity", "papers"} <= set(man["seconds_by_stage"]) and man["model"] == cfg.model
    assert {"generate_world", "review_world", "repair_world", "check_paper_integrity"} <= set(man["prompts"])


def test_world_review_failure_stops_with_the_issue_record(tmp_path, monkeypatch):
    fake_rest(monkeypatch, [])
    ops = {"ops": [{"op": "upsert", "table": "propositions", "item": {**raw3()["propositions"][0], "statement": "x"}}]}
    cfg, _ = cfg_for(tmp_path, review=review_reply(("conflict_unexplained", ["K03"], "d")), repair=ops)
    with pytest.raises(StageError):
        generate.generate_collection(IDEA, cfg)
    priv = cfg.out / "private"
    man = json.loads((priv / "manifest.json").read_text())
    assert man["status"] == "failed" and man["failed_stage"] == "world" and "left open" in man["error"]
    assert man["artifacts"]["world_review.json"] == "private/world_review.json" and "world" not in man["artifacts"]
    assert json.loads((priv / "failure_details.json").read_text())["unresolved"][0]["targets"] == ["K03"]
    assert not (cfg.out / "public" / "questions.json").exists() and (priv / "calls_log.json").exists()


@pytest.mark.parametrize("fail_at", ["papers", "qf_gold"])
def test_failure_writes_failed_manifest_and_reraises(tmp_path, monkeypatch, fail_at):
    fake_rest(monkeypatch, [], fail_at=fail_at)
    cfg, _ = cfg_for(tmp_path)
    with pytest.raises(StageError):
        generate.generate_collection(IDEA, cfg)
    man = json.loads((cfg.out / "private" / "manifest.json").read_text())
    assert man["status"] == "failed" and man["failed_stage"] == fail_at and "boom" in man["error"]
    assert "world" in man["artifacts"] and fail_at not in man["artifacts"] and man["events"]


def test_integrity_failure_names_the_stage_and_keeps_the_report(tmp_path, monkeypatch):
    fake_rest(monkeypatch, [])
    bad = {"issues": [{"kind": "missing_contribution", "passages": [], "promised": "C1", "detail": "never stated"}]}
    cfg, _ = cfg_for(tmp_path, check=bad, paragraphs=lambda p: {"blocks": []})
    with pytest.raises(StageError):
        generate.generate_collection(IDEA, cfg)
    man = json.loads((cfg.out / "private" / "manifest.json").read_text())
    assert man["failed_stage"] == "integrity" and man["artifacts"]["integrity.json"]
    assert json.loads((cfg.out / "private" / "failure_details.json").read_text())["remaining"]


def test_rerun_replays_finished_stages_and_recomputes_when_inputs_change(tmp_path, monkeypatch):
    calls: list = []
    fake_rest(monkeypatch, calls)
    cfg, ask = cfg_for(tmp_path)
    generate.generate_collection(IDEA, cfg)
    n_first, n_calls = len(calls), len(ask.calls)
    cfg2 = Config(out=cfg.out, ask=ask, n_papers=3, min_kept=1, workers=1)
    generate.generate_collection(IDEA, cfg2)
    assert len(calls) == n_first and len(ask.calls) == n_calls                   # every stage reused, no model call
    generate.generate_collection({**IDEA, "options": {"focus": "new"}}, Config(out=cfg.out, ask=ask, n_papers=3, min_kept=1, workers=1))
    assert len(calls) > n_first


def test_too_few_kept_questions_is_reported_not_hidden(tmp_path, monkeypatch):
    fake_rest(monkeypatch, [])
    cfg, _ = cfg_for(tmp_path)
    cfg.min_kept = 8
    assert generate.generate_collection(IDEA, cfg)["status"] == "insufficient_questions"


def test_options_reach_the_stage_functions(tmp_path, monkeypatch):
    seen = {}
    fake_rest(monkeypatch, [])
    real = benchmark.generate_questions_qf
    monkeypatch.setattr(benchmark, "generate_questions_qf", lambda p, s, o, c: seen.setdefault("questions", o) and real(p, s, o, c))
    cfg, ask = cfg_for(tmp_path)
    generate.generate_collection({"text": "x", "options": {"focus": "f"}}, cfg)
    assert seen == {"questions": {"focus": "f"}}
    assert '"focus": "f"' in json.dumps(json.loads((cfg.out / "private" / "briefs.json").read_text())["PaperA"]["options"])


def test_main_parses_options_and_has_no_ledger_first_flag(tmp_path, monkeypatch):
    got = {}
    monkeypatch.setattr(generate, "generate_collection",
                        lambda idea, cfg: got.update(idea=idea, cfg=cfg) or {"status": "ok", "seconds": 0, "calls": {},
                                                                              "usage_by_stage": {}, "counts": {}, "reuse": []})
    monkeypatch.setattr("sys.argv", ["g", "--idea", "x", "--options", '{"citation_errors": 2}', "--out", str(tmp_path / "o"),
                                     "--papers", "2", "--questions", "5", "--candidates", "9", "--budgets", '{"blind": 1000}',
                                     "--total-budget", "1000000"])
    monkeypatch.setattr(generate, "Config", lambda **kw: Config(ask=lambda p: "{}", **kw))
    generate.main()
    assert got["idea"] == {"text": "x", "options": {"citation_errors": 2}}
    assert (got["cfg"].n_papers, got["cfg"].n_questions, got["cfg"].n_candidates) == (2, 5, 9)
    assert got["cfg"].budgets == {"blind": 1000} and got["cfg"].total_budget == 1000000
    monkeypatch.setattr("sys.argv", ["g", "--idea", "x", "--out", str(tmp_path / "d")])
    generate.main()
    assert got["cfg"].total_budget == generate.DEFAULT_TOTAL_BUDGET == 2_000_000      # the cap is on by default
    monkeypatch.setattr("sys.argv", ["g", "--idea", "x", "--out", str(tmp_path / "p"), "--ledger-questions"])
    with pytest.raises(SystemExit):
        generate.main()


def test_manifest_records_code_version():
    v = generate.code_version()
    assert len(v["source_sha256"]) == 16 and v["source_files"] > 15 and set(v) >= {"git_describe", "git_commit", "git_dirty"}
    assert v["source_sha256"] == generate.code_version()["source_sha256"]


def test_stage_prompts_name_only_existing_prompts():
    from paperfactory.kgbench.llm import PROMPTS
    for stage, names in generate.STAGE_PROMPTS.items():
        for n in names:
            assert (PROMPTS / f"{n}.md").exists(), (stage, n)
    assert "plan" not in generate.STAGE_PROMPTS and "ledger" not in generate.STAGE_PROMPTS
