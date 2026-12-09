import json

import pytest

from paperfactory.kgbench import llm
from paperfactory.kgbench.llm import Config, StageError


@pytest.fixture
def prompts(tmp_path, monkeypatch):
    d = tmp_path / "prompts"
    d.mkdir()
    (d / "t.md").write_text("Task: say {{word}}.\n", encoding="utf-8")
    (d / "_policy.md").write_text("policy\n", encoding="utf-8")
    monkeypatch.setattr(llm, "PROMPTS", d)
    return d


def cfg_for(tmp_path, ask, **kw):
    return Config(out=tmp_path / "run", ask=ask, **kw)


def test_repair_prompt_contains_the_complete_previous_reply(tmp_path, prompts):
    big = json.dumps({"items": ["x" * 40] * 600})            # about 25k characters
    assert len(big) > 24_000
    seen = []

    def ask(p):
        seen.append(p)
        return big if len(seen) == 1 else '{"ok": true}'

    out = llm.ask_json(cfg_for(tmp_path, ask), "s", "t", lambda o: ["needs ok"] if "ok" not in o else [], word="hi")
    assert out == {"ok": True} and len(seen) == 2
    assert big in seen[1] and "needs ok" in seen[1] and seen[1].startswith(seen[0])


def test_check_crash_is_a_failure_not_an_exception(tmp_path, prompts):
    replies = iter(['{"a": 1}', '{"b": 2}'])

    def check(o):
        return [] if o["b"] == 2 else None.missing        # KeyError first, AttributeError never reached

    cfg = cfg_for(tmp_path, lambda p: next(replies), retries=1)
    assert llm.ask_json(cfg, "s", "t", check, word="x") == {"b": 2}
    assert not cfg.log[0]["ok"] and "wrong shape" in cfg.log[0]["fails"][0]
    for exc in (TypeError, AttributeError, IndexError):
        def boom(o, exc=exc):
            raise exc("bad")
        with pytest.raises(StageError):
            llm.ask_json(cfg_for(tmp_path, lambda p: "{}", retries=0), "s", "t", boom, word="x")


def test_invalid_json_fails_and_stage_error_names_the_stage(tmp_path, prompts):
    with pytest.raises(StageError) as e:
        llm.ask_json(cfg_for(tmp_path, lambda p: "no json here", retries=1), "my_stage", "t", word="x")
    assert e.value.stage == "my_stage" and "invalid output" in e.value.details["fails"][0]


def test_every_attempt_is_saved(tmp_path, prompts):
    replies = iter(["oops", '{"v": 1}'])
    cfg = cfg_for(tmp_path, lambda p: next(replies), retries=2)
    llm.ask_json(cfg, "study.generate", "t", word="x")
    files = sorted((cfg.out / "private" / "attempts").iterdir())
    assert [f.name for f in files] == ["0001_study.generate_0.json", "0002_study.generate_1.json"]
    first = json.loads(files[0].read_text())
    assert first["reply"] == "oops" and first["fails"] and first["stage"] == "study.generate"
    assert [r["attempt"] for r in cfg.log] == [0, 1] and cfg.log[0]["version"] == llm.prompt("t")[1]


def test_non_haiku_models_are_refused(tmp_path):
    with pytest.raises(ValueError, match="Haiku"):
        Config(out=tmp_path / "a", model="qwen-3", ask=lambda p: "x")
    Config(out=tmp_path / "b", model="claude-haiku-5-5", ask=lambda p: "x")


def test_effort_is_passed_to_asks_that_take_it(tmp_path, prompts):
    got = []

    def ask(p, effort=None):
        got.append(effort)
        return "{}"

    llm.ask_json(cfg_for(tmp_path, ask), "s", "t", effort="low", word="x")
    llm.ask_json(cfg_for(tmp_path, ask), "s", "t", word="x")
    assert got == ["low", None]


def test_cached_reuses_same_inputs_and_recomputes_when_inputs_change(tmp_path, prompts):
    cfg = cfg_for(tmp_path, lambda p: "{}")
    n = []

    def make():
        n.append(1)
        return {"v": len(n)}

    assert llm.cached(cfg, "stage", {"a": 1}, make) == {"v": 1}
    assert llm.cached(cfg, "stage", {"a": 1}, make) == {"v": 1} and len(n) == 1
    assert llm.cached(cfg, "stage", {"a": 2}, make) == {"v": 2}
    assert [e["event"] for e in cfg.events if e["stage"] == "stage"] == ["start", "done", "reused", "start", "done"]


def test_cached_recomputes_when_a_prompt_version_changes(tmp_path, prompts):
    cfg = cfg_for(tmp_path, lambda p: "{}")
    n = []
    llm.cached(cfg, "stage", {"a": 1}, lambda: n.append(1))
    (prompts / "t.md").write_text("Task: say {{word}} twice.\n", encoding="utf-8")
    llm.cached(cfg, "stage", {"a": 1}, lambda: n.append(1))
    assert len(n) == 2


def test_cached_failure_is_logged_and_not_stored(tmp_path, prompts):
    cfg = cfg_for(tmp_path, lambda p: "{}")

    def boom():
        raise RuntimeError("nope")

    with pytest.raises(RuntimeError):
        llm.cached(cfg, "stage", {}, boom)
    assert cfg.events[-1]["event"] == "failed" and "nope" in cfg.events[-1]["error"]
    assert not (cfg.out / "private" / "stages" / "stage.json").exists()


def test_usage_by_stage_counts_replays_as_not_new():
    log = [{"stage": "study.review.0", "prompt": "p", "ok": True, "cached": False, "in": 10, "out": 5, "thinking": 1},
           {"stage": "study.generate", "prompt": "p", "ok": False, "cached": False, "in": 20, "out": 7, "thinking": 2,
            "attempt": 1, "cost_usd": 0.5},
           {"stage": "papers:PaperA", "prompt": "p", "ok": True, "cached": True, "in": 1, "out": 1, "thinking": 0},
           {"stage": "papers:PaperB", "prompt": "p", "ok": True, "cached": False, "in": 2, "out": 2, "thinking": 0},
           {"stage": "filter", "ok": True}]                      # bookkeeping record: ignored
    u = llm.usage_by_stage(log)
    assert u["study"]["calls"] == 2 and u["study"]["failed"] == 1 and u["study"]["retry_calls"] == 1
    assert (u["study"]["new_in"], u["study"]["new_out"], u["study"]["new_cost_usd"]) == (30, 12, 0.5)
    assert u["papers"]["calls"] == 2 and u["papers"]["replayed_calls"] == 1
    assert (u["papers"]["replayed_in"], u["papers"]["new_in"], u["papers"]["new_out"]) == (1, 2, 2)
    assert "filter" not in u
    t = llm.usage_totals(log)
    assert (t["new_in"], t["replayed_in"], t["new_calls"]) == (32, 1, 3)


def test_usage_by_question_and_collection_budget(tmp_path):
    log = [{"stage": "blind:Q01", "prompt": "p", "ok": True, "cached": False, "in": 9, "out": 1},
           {"stage": "judge.repaired:Q01", "prompt": "p", "ok": True, "cached": True, "in": 4, "out": 1},
           {"stage": "gold:Q01", "prompt": "p", "ok": True, "cached": False, "in": 7, "out": 1}]
    u = llm.usage_by_question(log)
    assert u["Q01"]["calls"] == 2 and u["Q01"]["replayed_in"] == 4 and u["shared"]["new_in"] == 7
    cfg = llm.Config(out=tmp_path, ask=lambda p: "x", total_budget=10)
    cfg.spend("blind:Q01", 6)
    with pytest.raises(llm.StageError) as e:
        cfg.spend("judge:Q01", 6)
    assert e.value.details["scope"] == "collection"


def check_item(it):
    return [] if isinstance(it, dict) and isinstance(it.get("v"), int) else ["v must be an int"]


def test_ask_items_returns_valid_and_rejected_items_after_the_last_attempt(tmp_path, prompts):
    reply = json.dumps({"items": [{"id": "a", "v": 1}, {"id": "b", "v": "x"}, {"id": "c", "v": 3}]})
    seen = []

    def ask(p):
        seen.append(p)
        return reply
    cfg = cfg_for(tmp_path, ask)
    good, bad = llm.ask_items(cfg, "s", "t", "items", check_item, ident=lambda i: i["id"], expected=["a", "b", "c"],
                              word="x")
    assert [g["id"] for g in good] == ["a", "c"] and [b["id"] for b in bad] == ["b"]
    assert len(seen) == cfg.retries + 1                       # item failures are repaired while attempts remain
    assert any(e["event"] == "items_rejected" for e in cfg.events)


def test_ask_items_missing_expected_item_is_rejected_not_dropped(tmp_path, prompts):
    good, bad = llm.ask_items(cfg_for(tmp_path, lambda p: '{"items": [{"id": "a", "v": 1}]}', retries=0), "s", "t",
                              "items", check_item, ident=lambda i: i["id"], expected=["a", "b"], word="x")
    assert len(good) == 1 and bad[0]["id"] == "b" and bad[0]["item"] is None


def test_ask_items_invalid_envelope_raises(tmp_path, prompts):
    with pytest.raises(StageError):
        llm.ask_items(cfg_for(tmp_path, lambda p: '{"other": []}', retries=1), "s", "t", "items", check_item, word="x")


def test_resume_counts_tokens_of_earlier_runs_against_the_collection_budget(tmp_path):
    """Regression (run simplified_legal_002 spent 1.35M against a 1.2M cap): a resumed run must start its collection
    counter at what private/calls.jsonl already records, so the cap holds for the whole collection."""
    priv = tmp_path / "private"
    priv.mkdir(parents=True)
    recs = [{"key": "a", "reply": "x", "usage": {"input_tokens": 40, "cache_read_input_tokens": 10,
                                                   "cache_creation_input_tokens": 5, "output_tokens": 25}},
            {"key": "b", "reply": "y", "usage": {"input_tokens": 15, "output_tokens": 5}},
            {"key": "c", "reply": "z"}]                                    # a record without usage counts as 0
    (priv / "calls.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    assert llm.recorded_tokens(priv / "calls.jsonl") == 100
    cfg = llm.Config(out=tmp_path, ask=lambda p: "x", total_budget=120)
    assert cfg.spent_before == 100
    cfg.spend("blind:Q01", 15)                                             # 115 <= 120
    with pytest.raises(llm.StageError) as e:
        cfg.spend("judge:Q01", 10)                                         # 125 > 120 although this run spent 25
    assert e.value.details == {"budget": 120, "spent": 125, "spent_before_this_run": 100, "scope": "collection"}
    fresh = llm.Config(out=tmp_path / "new", ask=lambda p: "x", total_budget=120)
    assert fresh.spent_before == 0


def test_budget_raises_when_new_tokens_exceed(tmp_path, prompts):
    cfg = cfg_for(tmp_path, lambda p: ('{}', {"input_tokens": 60, "output_tokens": 50}, False), budgets={"study": 100})
    llm.ask_json(cfg, "papers.A", "t", word="x")                # other stage prefix: no budget
    with pytest.raises(StageError, match="budget"):
        llm.ask_json(cfg, "study.generate", "t", word="x")      # 110 new tokens > 100
    replay = cfg_for(tmp_path / "r", lambda p: ('{}', {"input_tokens": 600, "output_tokens": 500}, True),
                     budgets={"study": 100})
    llm.ask_json(replay, "study.generate", "t", word="x")        # replayed calls are free
    assert llm.usage_by_stage(replay.log)["study"]["new_in"] == 0


def test_stage_key_changes_only_when_the_stages_own_prompts_change(tmp_path, prompts):
    (prompts / "u.md").write_text("Task: other.\n", encoding="utf-8")
    cfg = cfg_for(tmp_path, lambda p: "{}")
    k = llm.stage_key(cfg, "s", {"a": 1}, prompts=["t"])
    (prompts / "u.md").write_text("Task: other changed.\n", encoding="utf-8")
    assert llm.stage_key(cfg, "s", {"a": 1}, prompts=["t"]) == k
    (prompts / "t.md").write_text("Task: say {{word}} twice.\n", encoding="utf-8")
    assert llm.stage_key(cfg, "s", {"a": 1}, prompts=["t"]) != k
