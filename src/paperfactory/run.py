"""Run the writer on an input folder and write the checked papers (`paperfactory write`, `python -m paperfactory.run`).

Input folder (the toy input in tests/data/toy has this shape; phase 4 writes the real one):
  world.json            IR world (ir.py)                     plans/<P>.json     IR plans (outline.py)
  tables/<T>.json       table specs (tables.py)              settings/<P>.json  settings sheets
  forms.jsonl           form cards (Webis pack shape)        references.jsonl   reference pool
  style.json            {section kind | "default": [real Webis paragraphs]}
  ranges.jsonl          optional: range evidence; its `sources` values are never printed
Without forms/references/ranges in the folder, the Webis pack (`paperfactory.packs.webis.load_pack`) is used (real
and synthetic form cards); without style.json, the toy input's real Webis paragraphs.
A fact-planner folder (`paperfactory plan-facts`: world.json + plans/P<n>.json in `fact-plan-1`) is converted by
factplan.prepare (IR plans, tables, settings sheets, difficulty levels); the converted input is saved under
<out>/input/ and every question fact's level is checked on the finished paper (checks.difficulty).

Output folder: papers/<P>.md (final Markdown), papers/<P>.json (paper.schema.json: text, spans and numbers with
character positions, problems, calls), papers/<P>.marked.md (the writer's marked text per section),
papers/<P>.log.json (per section: calls, problems, polish outcome), papers/<P>.checks.json (planned places found,
difficulty per question fact), report.json, calls-cache.jsonl (Haiku)."""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from paperfactory import checks, factplan, ir, outline, tables as tables_, writer as writer_
from paperfactory.files import write_json, write_text

TOY = Path(__file__).resolve().parent / "tests" / "data" / "toy"


def _jsonl(p: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def load(src: Path, seed: int = 7) -> dict[str, Any]:
    rd = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
    inp = {"world": rd(src / "world.json"),
           "plans": {p.stem: rd(p) for p in sorted((src / "plans").glob("*.json"))},
           "tables": {p.stem: rd(p) for p in sorted((src / "tables").glob("*.json"))},
           "settings": {p.stem: rd(p) for p in sorted((src / "settings").glob("*.json"))},
           "forms": {f["id"]: f for f in _jsonl(src / "forms.jsonl")},
           "pool": {r["id"]: r for r in _jsonl(src / "references.jsonl")},
           "ranges": _jsonl(src / "ranges.jsonl"),
           "style": rd(src / "style.json") if (src / "style.json").exists() else {},
           "vocab": {}, "levels": {}}
    if not inp["forms"] or not inp["pool"]:
        from paperfactory.packs.webis import load_pack       # the Webis pack (built separately)
        pack = load_pack()
        inp["forms"] = inp["forms"] or {f["id"]: f for f in pack["forms"] + pack.get("forms_synthetic", [])}
        inp["pool"] = inp["pool"] or {r["id"]: r for r in pack["references"]}
        inp["ranges"] = inp["ranges"] or pack.get("ranges", [])
        v = pack.get("vocab", {})
        inp["vocab"] = {"datasets": [n for d in v.get("datasets", []) for n in [d["name"], *d.get("aliases", [])]],
                        "models": [n for k in ("baselines", "encoders") for d in v.get(k, [])
                                   for n in [d["name"], *d.get("aliases", [])]]}
    if not inp["style"] and (TOY / "style.json").exists():
        inp["style"] = json.loads((TOY / "style.json").read_text(encoding="utf-8"))
    if factplan.is_fact_plan(src):
        inp = factplan.prepare(inp, seed)
    return inp


GATE = {"nested-span", "unmatched-span", "bad-marker", "unclosed-span", "unknown-span", "repeated-span", "empty-span",
        "thin-span", "slot-outside-span", "missing-span", "table-token", "unknown-citation", "heading-in-body",
        "typed-citation", "span-names"}


def _gate(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The marker-gate problems (checks.markers and span_names) left after repairs."""
    return [p for p in problems if p["level"] == "error" and p["check"] in GATE]


def forbidden_values(ranges: list[dict[str, Any]], datasets: set[str] | None = None) -> list[float]:
    """Real published values (range evidence). With `datasets` (names), only the ranges of those datasets count:
    a paper on made-up datasets has no real values to avoid (decided 7 Dec: the forbidden list applies only where
    real names are kept)."""
    return [s["value"] for r in ranges if datasets is None or r.get("dataset") in datasets
            for s in r.get("sources", []) if isinstance(s.get("value"), (int, float))]


def check_input(inp: dict[str, Any]) -> list[str]:
    forb = forbidden_values(inp["ranges"])
    errs = ir.check_world(inp["world"], forb)
    for pid, plan in inp["plans"].items():
        card = inp["forms"].get(plan.get("donor"))
        if card is None:
            errs.append(f"plan {pid}: no form card {plan.get('donor')}")
            continue
        errs += outline.check(plan, inp["world"], card, inp["tables"], inp["settings"].get(pid, {}), inp["pool"])
        for t in plan.get("tables", []):
            if t in inp["tables"]:
                errs += tables_.check(inp["tables"][t], inp["world"], inp["settings"].get(pid),
                                      factplan.paper_numbers(inp["world"], pid))
        by = ir.facts_by_id(inp["world"])
        for fid, lv in inp.get("levels", {}).get(pid, {}).items():
            if lv["level"] == "D4" and (by[fid]["kind"] != "result" or lv.get("relative_to") not in by):
                errs.append(f"plan {pid}: {fid} is D4 but has no result to be relative to")
    return errs


def save_input(inp: dict[str, Any], dest: Path) -> None:
    """The converted writer input, so a run can be re-read and checked by hand."""
    write_json(dest / "world.json", inp["world"])
    for pid, p in inp["plans"].items():
        write_json(dest / "plans" / f"{pid}.json", p)
        write_json(dest / "settings" / f"{pid}.json", inp["settings"][pid])
    for t, spec in inp["tables"].items():
        write_json(dest / "tables" / f"{t}.json", spec)
    write_json(dest / "levels.json", inp["levels"])


def run(src: Path, out: Path, writer: str = "fake", papers: list[str] | None = None, cache: Path | None = None,
        polish: bool = True, seed: int = 7, ignore_world_errors: bool = False) -> dict[str, Any]:
    inp = load(src, seed)
    errs = check_input(inp)
    world_errs = ir.check_world(inp["world"], forbidden_values(inp["ranges"]))
    if ignore_world_errors:
        errs = [e for e in errs if e not in world_errs]
    if errs:
        raise SystemExit("the input does not pass its checks:\n- " + "\n- ".join(errs))
    out.mkdir(parents=True, exist_ok=True)
    (out / "papers").mkdir(exist_ok=True)
    if inp.get("fact_plans"):
        save_input(inp, out / "input")
    pids = papers or sorted(inp["plans"])

    def make_writer() -> writer_.Writer:
        if writer == "fake":
            return writer_.FakeWriter()
        if writer == "haiku":
            return writer_.HaikuWriter(cache or out / "calls-cache.jsonl")
        raise ValueError(f"unknown writer {writer!r}")

    def one(pid: str) -> dict[str, Any]:
        plan = inp["plans"][pid]
        named = {ir.name(inp["world"], d) for d in inp["settings"][pid].get("datasets", [])}
        forb = forbidden_values(inp["ranges"], named)
        paper, extra = writer_.write_paper(plan, inp["world"], inp["tables"], inp["settings"][pid], inp["pool"],
                                           inp["style"], make_writer(), forb, inp["vocab"], polish=polish,
                                           levels=inp["levels"].get(pid))
        d = out / "papers"
        if paper["status"] == "ok":
            write_text(d / f"{pid}.md", paper["text"])
        else:
            write_text(d / f"{pid}.failed.md", extra["draft_text"])
        write_json(d / f"{pid}.json", paper)
        write_text(d / f"{pid}.marked.md", "\n\n".join(f"<!-- {k} -->\n{v}" for k, v in extra["bodies"].items()))
        write_json(d / f"{pid}.log.json", extra["log"])
        write_json(d / f"{pid}.checks.json", {"placements": extra["placements"], "difficulty": extra["difficulty"]})
        calls = paper["calls"]
        made = [c for c in calls if c.get("ok") is not False and c.get("model") != "fake"]
        return {"status": paper["status"], "problems": [p for p in paper["problems"] if p["level"] == "error"],
                "warnings": [p for p in paper["problems"] if p["level"] != "error"],
                "calls": len(calls), "words": len(paper["text"].split()),
                "tokens_in": sum(c.get("input_tokens", 0) for c in made if not c.get("cached")),
                "tokens_out": sum(c.get("output_tokens", 0) for c in made if not c.get("cached")),
                "cached_calls": sum(bool(c.get("cached")) for c in calls),
                "repairs": paper["repairs"], "polish": {e["section"]: e["polish"] for e in extra["log"]},
                "spans": len(paper["spans"]), "numbers": len(paper["numbers"]),
                "sections": len(plan["sections"]), "tables": len(plan["tables"]),
                "marker_gate": {e["section"]: [p["check"] for p in _gate(e["problems"])] for e in extra["log"]},
                "placements": {"planned": len(extra["placements"]),
                               "found": sum(p["found"] for p in extra["placements"]),
                               "missing": [p for p in extra["placements"] if not p["found"]]},
                "difficulty": extra["difficulty"]}

    with ThreadPoolExecutor(max_workers=max(1, len(pids))) as ex:
        results = dict(zip(pids, ex.map(one, pids)))
    report = {"input": str(src), "writer": writer, "papers": results, "world_problems": world_errs,
              "checks": list(checks.SECTION_CHECKS) + ["repeats", "xrefs", "final", "real_values", "positions",
                                                       "schema"]}
    write_json(out / "report.json", report)
    return report


if __name__ == "__main__":
    from paperfactory.cli import main
    sys.exit(main(["write", *sys.argv[1:]]))
