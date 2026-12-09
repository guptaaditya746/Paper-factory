import json

import pytest

from paperfactory.kgbench import baseline, benchmark, generate, validation
from paperfactory.kgbench.llm import Config, StageError

IDEA = {"text": "how readers judge the credibility of anonymous online reviews", "options": {}}
NOTICE_LINE = "Synthetic paper generated"


def plan_obj(n=3):
    ids = "ABCDEFG"[:n]
    return {"papers": [{"id": f"Paper{i}", "title": f"Title Number {i}", "year": 2018 + k, "contribution": f"does thing {i}"}
                       for k, i in enumerate(ids)],
            "cites": [{"from": f"Paper{ids[k]}", "to": f"Paper{ids[k - 1]}", "kind": "extends", "how": f"builds on {ids[k - 1]}"}
                      for k in range(1, n)]}


def paper_md(title, cited=()):
    body = " ".join(["Readers weigh many cues when judging a review."] * 200)
    refs = "\n".join(f"- {c} ({y})" for c, y in cited)
    return (f"# {title}\n\n## Abstract\n\nWe study reviews. Results are discussed.\n\n## Introduction\n\n{body}\n\n"
            + "".join(f"We build on {c}.\n\n" for c, _ in cited) + f"## Conclusion\n\nDone.\n\n## References\n\n{refs}\n")


def ask_fn(plan, seen):
    def ask(prompt):
        if prompt.startswith("Task: turn a research idea into a short plan"):
            seen.append("plan")
            return json.dumps(plan)
        assert prompt.startswith("Task: write one complete scientific paper in Markdown from the plan")
        pid = prompt.split("THIS PAPER: ")[-1].split()[0]
        seen.append(pid)
        by = {p["id"]: p for p in plan["papers"]}
        return paper_md(by[pid]["title"], [(by[c["to"]]["title"], by[c["to"]]["year"]) for c in plan["cites"] if c["from"] == pid])
    return ask


def fake_downstream(monkeypatch, tag):
    monkeypatch.setattr(benchmark, "generate_questions_qf",
                        lambda p, s, pl, o, c: tag.append(("study", s)) or
                        [{"id": "Q01", "category": "factual", "question": "What do readers weigh?", "targets": ["x"]}])
    monkeypatch.setattr(benchmark, "generate_gold_qf",
                        lambda c, p, s, cfg: {"gold": [{"question_id": "Q01", "reference_answer": "cues", "required_propositions": []}],
                                              "ledger": {"documents": {}, "evidence": [], "refs": {}, "occurrences": []},
                                              "revisions": {}, "dropped": []})
    monkeypatch.setattr(validation, "validate_benchmark",
                        lambda p, c, g, l, cfg: {"questions": [{"id": "Q01", "category": "factual", "question": "What do readers weigh?", "status": "kept"}],
                                                 "gold": g, "report": {"kept": 1}, "review_queue": []})
    monkeypatch.setattr(benchmark, "select", lambda q, g, n: (q, g))
    monkeypatch.setattr(validation, "report_md", lambda r, c, g: "# report")


def test_plan_parsing_accepts_good_and_rejects_bad():
    assert baseline.check_plan(plan_obj(3), 3) == []
    assert baseline.check_plan(plan_obj(2), 3)                                     # wrong count
    bad = plan_obj(3)
    bad["cites"][0] = {"from": "PaperA", "to": "PaperB", "kind": "extends", "how": "x"}  # cites a later paper
    assert any("earlier" in f for f in baseline.check_plan(bad, 3))
    bad = plan_obj(3)
    bad["cites"] = bad["cites"][:1]                                                # PaperC unconnected
    assert any("connected" in f for f in baseline.check_plan(bad, 3))
    bad = plan_obj(3)
    bad["cites"][0]["kind"] = "praises"
    assert baseline.check_plan(bad, 3)
    assert baseline.check_plan("not json", 3)


def test_plan_call_retries_on_bad_json_then_parses(tmp_path):
    replies = iter(["no json here", json.dumps(plan_obj(3))])
    cfg = Config(out=tmp_path / "o", ask=lambda p: next(replies), n_papers=3)
    assert baseline.make_plan(IDEA, cfg) == plan_obj(3)


def test_stub_study_has_points_and_attributions_only_from_plan():
    s = baseline.stub_study(plan_obj(3), IDEA)
    pts = benchmark.study_points(s)
    assert [p["role"] for p in pts] == ["original"] * 3 + ["attribution"] * 2
    assert pts[3]["cites_paper"] == "PaperA" and pts[3]["paper"] == "PaperB"


def test_full_run_paper_count_manifest_and_separation(tmp_path, monkeypatch):
    tag, seen = [], []
    fake_downstream(monkeypatch, tag)
    cfg = Config(out=tmp_path / "base", ask=ask_fn(plan_obj(3), seen), n_papers=3, min_kept=1)
    m = baseline.generate_baseline(IDEA, cfg)
    out = cfg.out
    assert m["pipeline"] == "baseline_paper_first"
    assert json.loads((out / "private" / "manifest.json").read_text())["pipeline"] == "baseline_paper_first"
    assert m["status"] == "ok"
    assert seen[0] == "plan" and sorted(seen[1:]) == ["PaperA", "PaperB", "PaperC"]
    assert seen.index("PaperA") < seen.index("PaperB") < seen.index("PaperC")        # cited papers first
    files = sorted(p.name for p in (out / "public" / "papers").glob("*.md"))
    assert files == ["paper_a.md", "paper_b.md", "paper_c.md"]
    assert NOTICE_LINE in (out / "public" / "papers" / "paper_a.md").read_text()
    # same public/private layout as the proposed question-first pipeline
    assert sorted(p.name for p in (out / "public").iterdir()) == ["README.md", "papers", "questions.json"]
    assert json.loads((out / "public" / "questions.json").read_text()) == [{"id": "Q01", "question": "What do readers weigh?"}]
    for f in ("plan.json", "study.json", "gold.json", "validated.json", "validation.json", "manifest.json", "ledger.json",
              "calls_log.json", "review_queue.json"):
        assert (out / "private" / f).exists(), f
    assert not list((out / "public").rglob("gold*"))
    assert validation.check_public(out / "public", []) == []
    assert "plan" not in " ".join(p.name for p in (out / "public").rglob("*"))


def test_failure_marks_pipeline_and_reraises(tmp_path, monkeypatch):
    fake_downstream(monkeypatch, [])
    cfg = Config(out=tmp_path / "base", ask=lambda p: "not json", n_papers=3, retries=0)
    with pytest.raises(StageError):
        baseline.generate_baseline(IDEA, cfg)
    man = json.loads((cfg.out / "private" / "manifest.json").read_text())
    assert man["pipeline"] == "baseline_paper_first" and man["status"] == "failed" and man["failed_stage"] == "plan"


def test_paper_check_flags_missing_title_and_short():
    fails = baseline.check_paper("# Other\n\n## Abstract\nx\n", "Right Title", [{"title": "Earlier", "year": 2018}])
    assert any("title" in f for f in fails) and any("too short" in f for f in fails)
    assert any("Earlier" in f for f in fails)


def test_shared_downstream_is_generates_function():
    assert baseline.G._question_first is generate._question_first and baseline.G._write_outputs is generate._write_outputs


# ---------------------------------------------------------------- citation integrity (no citations to the future)

PRACTICE_001 = "runs/kgbench/baseline_practice_001"
COLL = [{"title": "Cues Of Trust", "year": 2019}, {"title": "How Readers Explain Trust", "year": 2021},
        {"title": "Credibility Without Identity", "year": 2024}]


def test_check_citations_flags_future_papers_and_wrong_year():
    from paperfactory.kgbench import papers as P
    a = COLL[0]
    ok = "We study cues.\n\n## References\n\nCues Of Trust (2019).\n"
    assert P.check_citations(ok, COLL[1], COLL, ["Cues Of Trust"]) == []
    future = "We study cues.\n\n## References\n\nHow Readers Explain Trust (2021). A study.\n"
    assert any("later paper" in f for f in P.check_citations(future, a, COLL, []))
    assert any("later years" in f for f in P.check_citations("Work in 2024 shows this.", a, COLL))
    assert P.check_citations("A budget of 2048 tokens was used.", a, COLL) == []
    wrong = "See Cues Of Trust (2020).\n"
    assert any("recorded as 2019" in f for f in P.check_citations(wrong, COLL[1], COLL, ["Cues Of Trust"]))
    same = [{"title": "X One", "year": 2020}, {"title": "Y Two", "year": 2020}]
    assert P.check_citations("See Y Two (2020).", same[0], same, []) and not P.check_citations("See Y Two (2020).", same[0], same, ["Y Two"])


def test_baseline_check_paper_uses_shared_check():
    plan = plan_obj(3)
    by = plan["papers"]
    cited = [{"title": by[0]["title"], "year": by[0]["year"], "how": "x", "abstract": "y"}]
    good = paper_md(by[1]["title"], [(by[0]["title"], by[0]["year"])])
    assert baseline.check_paper(good, by[1]["title"], cited, by[1], by) == []
    future = good.replace("## Conclusion", f"Later, {by[2]['title']} ({by[2]['year']}) changed this.\n\n## Conclusion")
    assert any("later paper" in f for f in baseline.check_paper(future, by[1]["title"], cited, by[1], by))


def test_plan_years_must_not_decrease_or_cite_forward():
    plan = plan_obj(3)
    plan["papers"][1]["year"] = 2017
    assert any("oldest first" in f for f in baseline.check_plan(plan, 3))


def test_recorded_practice_001_anachronism():
    """The recorded invalid practice run: PaperA (2019) lists the 2021 and 2024 papers in its References."""
    from pathlib import Path
    from paperfactory.kgbench import papers as P
    root = Path(__file__).resolve().parents[6] / PRACTICE_001
    if not root.exists():
        pytest.skip("runs/kgbench/baseline_practice_001 not available")
    plan = json.loads((root / "private/plan.json").read_text())
    md = (root / "public/papers/paper_a.md").read_text()
    a = plan["papers"][0]
    fails = P.check_citations(md, a, plan["papers"], [])
    assert a["year"] == 2019 and len([f for f in fails if "later paper" in f]) == 2
    assert baseline.check_paper(md, a["title"], [], a, plan["papers"])
