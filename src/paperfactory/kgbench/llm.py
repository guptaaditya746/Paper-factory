"""Shared plumbing for kgbench: the Haiku caller, prompt loading, JSON calls with bounded repair, stage cache.

Every LLM call in kgbench goes through `ask_json`, `ask_items` or `ask_text`. Python does the checks.

Rules this module enforces:
- Haiku only: `Config` refuses any model id without "haiku".
- Nothing is cut: a repair prompt carries the complete previous reply.
- Every attempt is logged (stage, prompt version, attempt, ok, failures, usage, cached) and its raw reply kept
  under private/attempts/, so a failed run can be inspected.
- Per-item calls (`ask_items`): one malformed item fails only itself; only a malformed envelope fails the call.
- Per-stage retries (`Config.retries_by_stage`) and token budgets for new calls (`Config.budgets`).
- Stage cache is keyed by content: hash(the stage's prompt versions + model + stage inputs). A changed prompt or
  a changed upstream output gives a new key, so stale outputs are never reused. `previous` gives the last value
  of a stage for explicit, checked reuse.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

PROMPTS = Path(__file__).parent / "prompts"
ONTOLOGY = Path(__file__).parent / "ontology" / "ontology.ttl"
DEFAULT_MODEL = os.environ.get("KGBENCH_MODEL", "claude-haiku-5-5")
CHECK_ERRORS = (ValueError, TypeError, KeyError, AttributeError, IndexError)
POLICY = "_policy"       # prompts/_policy.md: the shared content policy, filled into any {{policy}} placeholder


class StageError(RuntimeError):
    """A stage failed after its bounded attempts. `details` is saved in the failure manifest."""

    def __init__(self, stage: str, message: str, details: Any = None):
        super().__init__(f"{stage}: {message}")
        self.stage, self.details = stage, details


# ---------------------------------------------------------------- the Claude CLI caller

def make_ask(cache_file: Path, model: str, timeout: int = 900):
    """call(prompt, effort) -> (reply, usage, cached). The Claude CLI without tools; replies kept in a JSONL cache.

    Cache key = sha256(model + prompt) when effort is None (same key as paperfactory.grow, so older caches
    replay), else sha256(model + effort + prompt)."""
    lock = threading.Lock()
    cache: dict[str, dict] = {}
    if cache_file.exists():
        for line in cache_file.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            cache[r["key"]] = r

    def call(prompt: str, effort: str | None = None) -> tuple[str, dict, bool]:
        head = f"{model}\n" if effort is None else f"{model}\n{effort}\n"
        key = hashlib.sha256(f"{head}{prompt}".encode()).hexdigest()
        with lock:
            if key in cache:
                return cache[key]["reply"], cache[key].get("usage") or {}, True
        cmd = ["claude", "-p", "--model", model, "--tools", "", "--setting-sources", "", "--strict-mcp-config",
               "--no-session-persistence", "--output-format", "json"]
        if effort:
            cmd += ["--effort", effort]
        last = ""
        for attempt in range(4):
            with tempfile.TemporaryDirectory(prefix="kgbench-lm-") as empty:
                try:
                    done = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=empty, timeout=timeout)
                    out = json.loads(done.stdout)
                    if not out.get("is_error"):
                        rec = {"key": key, "model": model, "effort": effort, "reply": out["result"],
                               "usage": {**(out.get("usage") or {}), "cost_usd": out.get("total_cost_usd")}}
                        with lock:
                            cache[key] = rec
                            with cache_file.open("a", encoding="utf-8") as fh:
                                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        return rec["reply"], rec["usage"], False
                    last = str(out.get("result"))[:300]
                except (ValueError, subprocess.TimeoutExpired) as e:
                    last = f"{type(e).__name__}: {e}"[:300]
            time.sleep(10 * (attempt + 1))
        raise RuntimeError(f"claude failed 4 times: {last}")

    return call


def usage_numbers(u: dict) -> dict:
    """Input, output and thinking tokens from one CLI usage record. `in` is all input; `cache_read` is the part
    the API served from its prompt cache (billed at a fraction), `cache_write` the part it stored."""
    return {"in": sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
            "cache_read": u.get("cache_read_input_tokens") or 0,
            "cache_write": u.get("cache_creation_input_tokens") or 0,
            "out": u.get("output_tokens") or 0,
            "thinking": (u.get("output_tokens_details") or {}).get("thinking_tokens") or 0,
            "cost_usd": u.get("cost_usd") or 0}


def recorded_tokens(cache_file: Path) -> int:
    """New tokens (in + out) of every call already recorded in a collection's reply cache (private/calls.jsonl).
    Each paid call is written there exactly once, so this is what earlier runs into the same folder spent. A resumed
    run starts its collection counter here: the total budget caps the whole collection, not one invocation."""
    if not cache_file.exists():
        return 0
    total = 0
    for line in cache_file.read_text(encoding="utf-8").splitlines():
        try:
            n = usage_numbers(json.loads(line).get("usage") or {})
        except (ValueError, AttributeError):
            continue
        total += n["in"] + n["out"]
    return total


def stage_prefix(stage: str) -> str:
    """'integrity.check.PaperA' -> 'integrity', 'gold:Q01' -> 'gold'."""
    return stage.split(".")[0].split(":")[0]


# ---------------------------------------------------------------- config

@dataclass
class Config:
    out: Path                                   # collection folder: out/public, out/private
    model: str = DEFAULT_MODEL
    workers: int = 20                           # parallel Haiku calls where stages allow it
    retries: int = 2                            # repair attempts after the first try, for ask_json / ask_text
    min_kept: int = 8                           # fewer kept questions fails the collection (operational floor)
    retries_by_stage: dict = field(default_factory=dict)  # stage prefix -> retries, overrides `retries`
    budgets: dict = field(default_factory=dict)  # stage prefix -> max NEW tokens (in + out, replays are free)
    total_budget: int | None = None             # max NEW tokens (in + out) over the whole collection, earlier
                                                # runs into the same folder included; None = unlimited
    n_papers: int = 3
    n_questions: int = 20                       # upper bound; fewer are released if fewer survive validation
    n_candidates: int = 28
    ask: Callable[..., Any] | None = None       # tests: prompt -> reply str. Real runs: built from make_ask
    log: list = field(default_factory=list)     # one record per attempt, see ask_json
    events: list = field(default_factory=list)  # stage-level events: {"stage","event","seconds",...}

    def __post_init__(self):
        if "haiku" not in self.model.lower():
            raise ValueError(f"kgbench production runs use Haiku only, got model {self.model!r}")
        self.out = Path(self.out)
        (self.out / "public" / "papers").mkdir(parents=True, exist_ok=True)
        (self.out / "private" / "attempts").mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.spent: dict[str, int] = {}
        self.spent_before = recorded_tokens(self.out / "private" / "calls.jsonl")   # earlier runs into this folder
        if self.ask is None:
            self._call = make_ask(self.out / "private" / "calls.jsonl", self.model)
        else:
            user = self.ask
            takes_effort = "effort" in inspect.signature(user).parameters

            def wrapped(p: str, effort: str | None = None):
                r = user(p, effort=effort) if takes_effort else user(p)
                return (r, {}, False) if isinstance(r, str) else r
            self._call = wrapped

    def call(self, prompt: str, effort: str | None = None) -> tuple[str, dict, bool]:
        return self._call(prompt, effort)

    def record(self, rec: dict) -> int:
        with self._lock:
            self.log.append(rec)
            return len(self.log)

    def tries(self, stage: str, retries: int | None = None) -> int:
        if retries is not None:
            return retries
        return self.retries_by_stage.get(stage_prefix(stage), self.retries)

    def spend(self, stage: str, tokens: int) -> None:
        """Count new tokens against the stage budget; StageError when it is exceeded."""
        k = stage_prefix(stage)
        with self._lock:
            self.spent[k] = self.spent.get(k, 0) + tokens
            over = k in self.budgets and self.spent[k] > self.budgets[k]
            total = self.spent_before + sum(self.spent.values())
        if over:
            raise StageError(stage, f"token budget exceeded: {self.spent[k]} new tokens > {self.budgets[k]}",
                             {"budget": self.budgets[k], "spent": self.spent[k]})
        if self.total_budget is not None and total > self.total_budget:
            raise StageError(stage, f"collection token budget exceeded: {total} new tokens > {self.total_budget}",
                             {"budget": self.total_budget, "spent": total, "spent_before_this_run": self.spent_before,
                              "scope": "collection"})

    def event(self, stage: str, event: str, **extra) -> None:
        with self._lock:
            self.events.append({"stage": stage, "event": event, "time": round(time.time(), 1), **extra})


# ---------------------------------------------------------------- prompts

def prompt(name: str) -> tuple[str, str]:
    """(template text, version) for prompts/<name>.md; version = first 10 hex of its sha256."""
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    return text, hashlib.sha256(text.encode()).hexdigest()[:10]


def prompt_versions(names=None) -> dict[str, str]:
    """{name: version} of all prompts, or of `names` plus the shared policy."""
    out = {p.stem: sha(p.read_text(encoding="utf-8"))[:10] for p in sorted(PROMPTS.glob("*.md"))}
    return out if names is None else {k: out[k] for k in sorted({*names, POLICY})}


def fill(template: str, **values: Any) -> str:
    """Replace {{key}} with values (dicts/lists dumped as indented JSON). Unknown {{x}} left alone."""
    def sub(m):
        k = m.group(1)
        if k not in values:
            return m.group(0)
        v = values[k]
        return v if isinstance(v, str) else json.dumps(v, indent=1, ensure_ascii=False)
    return re.sub(r"\{\{(\w+)\}\}", sub, template)


def parse_json(text: str) -> Any:
    """First JSON object or array in a reply (fenced or bare). Raises ValueError."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    body = m.group(1) if m else text
    starts = [i for i in (body.find("{"), body.find("[")) if i >= 0]
    if not starts:
        raise ValueError("no JSON in reply")
    return json.JSONDecoder().raw_decode(body[min(starts):])[0]


REPAIR = """Your previous answer failed these checks:
{fails}

Your previous answer, complete:
{previous}

Return the full corrected answer in the same format. Change only what the checks require; keep everything else exactly as it was."""


def _run_check(check, obj) -> list[str]:
    try:
        fails = check(obj) if check else []
    except CHECK_ERRORS as e:            # malformed reply that the check did not anticipate
        return [f"output has the wrong shape ({type(e).__name__}: {e})"]
    return [str(f) for f in fails]


def _attempt(cfg: Config, stage: str, name: str, version: str, attempt: int, text: str, effort: str | None,
             parse: Callable[[str], Any], check) -> tuple[Any, list[str], str]:
    t0 = time.time()
    reply, usage, hit = cfg.call(text, effort)
    nums = usage_numbers(usage)
    try:
        obj = parse(reply)
        fails = _run_check(check, obj)
    except ValueError as e:
        obj, fails = None, [f"invalid output: {e}"]
    n = cfg.record({"stage": stage, "prompt": name, "version": version, "attempt": attempt, "effort": effort,
                    "ok": not fails, "fails": fails, "cached": hit, "prompt_chars": len(text),
                    "reply_chars": len(reply), "seconds": round(time.time() - t0, 1), **nums})
    safe = re.sub(r"[^\w.-]", "_", stage)
    (cfg.out / "private" / "attempts" / f"{n:04d}_{safe}_{attempt}.json").write_text(
        json.dumps({"stage": stage, "prompt": name, "attempt": attempt, "fails": fails, "reply": reply},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    if not hit:
        cfg.spend(stage, nums["in"] + nums["out"])
    return obj, fails, reply


def _ask(cfg, stage, name, check, effort, retries, parse, values, accept_last=None):
    """The bounded attempt loop. `accept_last(obj)`: on the last attempt, return a failing but usable reply
    (per-item mode: the envelope is valid and the caller splits valid from invalid items)."""
    tpl, version = prompt(name)
    if "{{policy}}" in tpl:
        values = {"policy": prompt(POLICY)[0].strip(), **values}
    base = fill(tpl, **values)
    text, fails = base, ["not run"]
    tries = cfg.tries(stage, retries)
    for attempt in range(tries + 1):
        obj, fails, reply = _attempt(cfg, stage, name, version, attempt, text, effort, parse, check)
        if not fails:
            return obj
        if attempt == tries and obj is not None and accept_last is not None and accept_last(obj):
            return obj
        text = base + "\n\n" + REPAIR.format(fails="\n".join(f"- {f}" for f in fails), previous=reply)
    raise StageError(stage, f"{name} failed after {tries + 1} tries", {"fails": fails})


def ask_json(cfg: Config, stage: str, name: str, check: Callable[[Any], list[str]] | None = None, *,
             effort: str | None = None, retries: int | None = None, **values) -> Any:
    """One typed Haiku call: fill prompts/<name>.md, parse JSON, run `check` (list of failure strings; a crash in
    the check counts as a failure), repair with the complete previous reply up to `retries` (default
    cfg.tries(stage)). Raises StageError when all attempts fail."""
    return _ask(cfg, stage, name, check, effort, retries, parse_json, values)


def split_items(obj: Any, key: str, check_item: Callable[[Any], list[str]], ident: Callable[[Any], Any] | None = None,
                expected=None, envelope: Callable[[dict], list[str]] | None = None):
    """(valid items, rejected [{"id","item","fails"}], envelope failures) of a per-item reply.
    Envelope = an object with a list under `key` (+ `envelope(obj)` rules). `ident` names an item; with
    `expected`, unknown or repeated names are rejected and each expected name without a valid item is rejected
    with item None ("no entry returned")."""
    if not isinstance(obj, dict) or not isinstance(obj.get(key), list):
        return [], [], [f'expected a JSON object {{"{key}": [...]}}']
    env = [str(f) for f in (envelope(obj) if envelope else [])]
    good, bad, seen = [], [], set()
    want = None if expected is None else set(expected)
    for n, it in enumerate(obj[key]):
        try:
            name = ident(it) if ident else None
            f = [str(x) for x in check_item(it)]
        except CHECK_ERRORS as e:
            name, f = None, [f"wrong shape ({type(e).__name__}: {e})"]
        if not f and ident and want is not None and name not in want:
            f = [f"unknown id {name!r}"]
        if not f and ident and name in seen:
            f = [f"{name!r} given twice"]
        if f:
            bad.append({"id": name, "n": n, "item": it, "fails": f})
        else:
            good.append(it)
            seen.add(name)
    if want is not None:
        bad += [{"id": x, "n": None, "item": None, "fails": ["no entry returned"]}
                for x in expected if x not in seen and not any(b["id"] == x for b in bad)]
    return good, bad, env


def ask_items(cfg: Config, stage: str, name: str, key: str, check_item: Callable[[Any], list[str]], *,
              ident: Callable[[Any], Any] | None = None, expected=None, envelope=None, effort: str | None = None,
              retries: int | None = None, reply: dict | None = None, **values) -> tuple[list, list[dict]]:
    """Per-item Haiku call (CONTRACT 0, failure boundaries). Item failures are repaired while attempts remain;
    after the last attempt valid items are returned and invalid ones are returned separately (never silently
    dropped: the caller decides what an invalid item means). Only an invalid envelope raises StageError.
    `reply` (a dict) receives the accepted reply under "obj", for envelope fields besides the items."""
    def fails_of(obj):
        good, bad, env = split_items(obj, key, check_item, ident, expected, envelope)
        return env + [f"{b['id'] if b['id'] is not None else 'item ' + str(b['n'])}: {f}" for b in bad for f in b["fails"]]

    def usable(obj):
        return isinstance(obj, dict) and isinstance(obj.get(key), list) and not (envelope and envelope(obj))

    obj = _ask(cfg, stage, name, fails_of, effort, retries, parse_json, values, accept_last=usable)
    if reply is not None:
        reply["obj"] = obj
    good, bad, _ = split_items(obj, key, check_item, ident, expected, envelope)
    if bad:
        cfg.event(stage, "items_rejected", items=[{k: b[k] for k in ("id", "n", "fails")} for b in bad])
    return good, bad


def ask_text(cfg: Config, stage: str, name: str, check: Callable[[str], list[str]] | None = None, *,
             effort: str | None = None, retries: int | None = None, clean: Callable[[str], str] = str.strip,
             **values) -> str:
    """Like ask_json but the reply is text (e.g. Markdown), passed through `clean` before the check."""
    return _ask(cfg, stage, name, check, effort, retries, clean, values)


# ---------------------------------------------------------------- stage cache

def stage_key(cfg: Config, name: str, inputs: Any, prompts=None) -> str:
    """hash(stage, model, the versions of the prompts this stage uses (all prompts when None), ontology, inputs).
    Upstream changes reach a stage through its inputs; settings that matter belong in the inputs."""
    blob = json.dumps({"stage": name, "prompts": prompt_versions(prompts),
                       "ontology": sha(ONTOLOGY.read_text(encoding="utf-8")), "model": cfg.model, "inputs": inputs},
                      sort_keys=True, ensure_ascii=False, default=str)
    return sha(blob)[:16]


def previous(cfg: Config, name: str) -> Any:
    """The value last saved for a stage, whatever its key (None when absent). For explicit reuse only: the stage
    that takes it must check it against the current contracts."""
    p = cfg.out / "private" / "stages" / f"{name}.json"
    if not p.exists():
        return None
    saved = json.loads(p.read_text(encoding="utf-8"))
    return saved.get("value") if isinstance(saved, dict) else None


def cached(cfg: Config, name: str, inputs: Any, make: Callable[[], Any], prompts=None) -> Any:
    """Stage cache: private/stages/<name>.json holds {"key", "value"}; reused only when the key matches
    stage_key(inputs, prompts). Logs start/done/failed/reused events."""
    p = cfg.out / "private" / "stages" / f"{name}.json"
    key = stage_key(cfg, name, inputs, prompts)
    if p.exists():
        saved = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(saved, dict) and saved.get("key") == key:
            cfg.event(name, "reused", key=key)
            return saved["value"]
    t0 = time.time()
    cfg.event(name, "start", key=key)
    try:
        obj = make()
    except Exception as e:
        cfg.event(name, "failed", seconds=round(time.time() - t0, 1), error=f"{type(e).__name__}: {e}"[:500])
        raise
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"key": key, "value": obj}, indent=1, ensure_ascii=False), encoding="utf-8")
    cfg.event(name, "done", seconds=round(time.time() - t0, 1), key=key)
    return obj


def _bucket() -> dict:
    return {"calls": 0, "new_calls": 0, "replayed_calls": 0, "retry_calls": 0, "failed": 0,
            "new_in": 0, "new_out": 0, "new_thinking": 0, "new_cache_read": 0, "new_cache_write": 0,
            "replayed_in": 0, "replayed_out": 0, "new_cost_usd": 0.0, "seconds": 0.0}


def _add(b: dict, r: dict) -> None:
    b["calls"] += 1
    b["failed"] += not r.get("ok")
    b["retry_calls"] += (r.get("attempt") or 0) > 0
    b["seconds"] = round(b["seconds"] + (r.get("seconds") or 0), 1)
    if r.get("cached"):
        b["replayed_calls"] += 1
        b["replayed_in"] += r.get("in") or 0
        b["replayed_out"] += r.get("out") or 0
    else:
        b["new_calls"] += 1
        for k in ("in", "out", "thinking", "cache_read", "cache_write"):
            b[f"new_{k}"] += r.get(k) or 0
        b["new_cost_usd"] = round(b["new_cost_usd"] + (r.get("cost_usd") or 0), 5)


def usage_by_stage(log: list[dict]) -> dict:
    """{stage prefix: counts}. Replays from the reply cache are kept apart (`replayed_*`) and never counted as new;
    `new_*` are tokens of calls made in this run; `new_cache_read` is the part of new input the API served from its
    prompt cache; `retry_calls` are attempts after the first (repairs of malformed replies)."""
    out: dict[str, dict] = {}
    for r in log:
        if "prompt" not in r:                 # bookkeeping records (filters, drops), not calls
            continue
        _add(out.setdefault(stage_prefix(r["stage"]), _bucket()), r)
    return out


def usage_by_question(log: list[dict]) -> dict:
    """{question id: counts} for calls whose stage names a question ("blind:Q05", "judge.repaired:Q05");
    batch calls (candidates, gold, closed_book) are summed under "shared"."""
    out: dict[str, dict] = {}
    for r in log:
        if "prompt" not in r:
            continue
        m = re.search(r":(Q\d+)$", r["stage"])
        key = m.group(1) if m and stage_prefix(r["stage"]) not in ("gold", "closed_book") else "shared"
        _add(out.setdefault(key, _bucket()), r)
    return out


def usage_totals(log: list[dict]) -> dict:
    t = _bucket()
    for r in log:
        if "prompt" in r:
            _add(t, r)
    return t


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
