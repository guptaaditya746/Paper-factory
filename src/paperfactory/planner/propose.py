"""One question -> Sonnet's fact proposal (structured JSON; no numbers, no gold).

    SonnetProposer(cache_path).propose(question, known, errors=None) -> (proposal dict | None, call record)

The prompt is `prompts/propose_v2.md` (v1 kept) (docs/prompt-writing.md: one task, typed JSON output, examples). The user
prompt is canonical JSON of the question, the known names and the count fields, plus the previous errors on a
repair. The context holds only the pack's fixed names, never what other questions added, so each question's prompt
(and its cache key) does not depend on other replies. Replies are cached in a JsonlCache keyed by the prompt hash,
the model, the user prompt and the settings (modelcall.default_key): a rerun makes no call and gets the same reply.

The Claude gateway enforces no JSON schema, so the reply is plain text parsed here; check.py validates it.
`FixtureProposer` returns stored proposals (tests; no model)."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Protocol

from paperfactory.planner.context import COUNT_FIELDS, Known

PROMPTS = Path(__file__).resolve().parent / "prompts"
PROMPT_FILE = "propose_v3.md"   # v3: flat entities + probes; v2 kept; v1 kept: no setting on not_reported, no effect of a setting
MODEL = "claude-sonnet-5-5"
QUESTION_KEYS = ("id", "type", "question", "paper_type", "difficulty", "answerable", "papers", "facts_needed",
                 "traps", "entities", "note")


def user_prompt(question: dict[str, Any], known: Known, errors: list[str] | None = None,
                previous: Any = None) -> str:
    q = {k: question.get(k) for k in QUESTION_KEYS}
    body: dict[str, Any] = {
        "question": q,
        "known": {"datasets": sorted(known.by_kind("dataset")), "measures": sorted(known.by_kind("measure")),
                  "baselines": sorted(known.by_kind("baseline")), "tests": sorted(known.by_kind("test")),
                  "ranged_pairs": sorted(f"{d} x {m}" for d, m in known.ranges)},
        "count_fields": {g: list(f) for g, f in COUNT_FIELDS.items()},
    }
    if errors:
        body["errors"] = errors
        body["previous_plan"] = previous
    return json.dumps(body, ensure_ascii=False, sort_keys=True, indent=1)


def parse_reply(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """The JSON object in a reply (a code fence or prose around it is cut off); (None, reason) if none parses."""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        return None, "the reply holds no JSON object"
    try:
        obj = json.loads(t[start:end + 1])
    except json.JSONDecodeError as e:
        return None, f"the reply is not valid JSON ({e.msg} at character {e.pos})"
    if not isinstance(obj, dict):
        return None, "the reply is not a JSON object"
    return obj, None


class Proposer(Protocol):
    model: str

    def propose(self, question: dict[str, Any], known: Known, errors: list[str] | None = None,
                previous: Any = None) -> tuple[dict[str, Any] | None, dict[str, Any]]: ...


class SonnetProposer:
    """claude-sonnet-5-5 through the Claude gateway (modelcall); every reply cached in `cache_path`."""

    def __init__(self, cache_path: Path, model: str = MODEL, timeout_s: float = 900, max_tokens: int = 8000) -> None:
        os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
        from modelcall import JsonlCache, PlainTextReply, claude_model, load_prompt
        from modelcall.gateway import CallSettings
        self.prompt = load_prompt(PROMPTS / PROMPT_FILE, PlainTextReply)
        Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
        self.cache = JsonlCache(cache_path)
        self.model = model
        self.m = claude_model(model)
        self.settings = CallSettings(temperature=0.0, seed=0, max_tokens=max_tokens)
        self.timeout_s = timeout_s

    def propose(self, question: dict[str, Any], known: Known, errors: list[str] | None = None,
                previous: Any = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        from modelcall import ModelCallError, ask_sync, default_key
        user = user_prompt(question, known, errors, previous)
        key = default_key(self.prompt, user, self.m, self.settings)
        t0 = time.time()
        rec: dict[str, Any] = {"model": self.model, "prompt": self.prompt.name, "prompt_sha256": self.prompt.sha256,
                               "repair": bool(errors)}
        try:
            a = ask_sync(self.prompt, user, model=self.m, settings=self.settings, cache=self.cache, key=key,
                         timeout_s=self.timeout_s)
        except ModelCallError as e:
            rec.update(ok=False, reason=e.reason[:300])
            return None, rec
        obj, why = parse_reply(a.output.text)
        rec.update(ok=obj is not None, served_model=a.served_model, cached=a.cached, input_tokens=a.input_tokens,
                   output_tokens=a.output_tokens, seconds=round(time.time() - t0, 1), key=a.key)
        if obj is None:
            rec["reason"] = why
            rec["reply_head"] = a.output.text[:300]
        return obj, rec


class FixtureProposer:
    """Stored proposals by question id (tests): a list per question is used attempt by attempt (repairs)."""

    model = "fixture"

    def __init__(self, proposals: dict[str, Any]) -> None:
        self.proposals = proposals
        self.calls: dict[str, int] = {}

    def propose(self, question: dict[str, Any], known: Known, errors: list[str] | None = None,
                previous: Any = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        p = self.proposals.get(question["id"])
        n = self.calls.get(question["id"], 0)
        self.calls[question["id"]] = n + 1
        if isinstance(p, list):
            p = p[min(n, len(p) - 1)]
        return (json.loads(json.dumps(p)) if p is not None else None,
                {"model": "fixture", "ok": p is not None, "repair": bool(errors), "cached": True})
