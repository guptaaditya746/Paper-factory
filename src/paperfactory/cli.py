"""Command line: paperfactory lint | solve | write.

    paperfactory lint <input.yaml>            check a question input file (paper-builder input format)
    paperfactory solve <input.yaml>           facts that make every answer true -> runs/<dataset>/solution.json
    paperfactory write <input-dir> --out DIR [--writer fake|haiku] [--papers P1,P2]
                                              write the papers of an input folder (world.json, plans/, tables/,
                                              settings/, forms.jsonl, references.jsonl, style.json) and check them
    paperfactory write --toy --out DIR        the same on the toy input (src/paperfactory/tests/data/toy)
    paperfactory write --plan runs/webis-plan --papers P1,P15 --writer haiku --out runs/webis-pilot
                                              write from the fact planner's output (factplan converts it) and check
                                              each question fact's difficulty level (D1-D4)
    paperfactory plan-facts --questions inputs/webis/questions.yaml --out runs/webis-plan --seed 7
                                              Sonnet proposes the facts each question needs; code checks them,
                                              freezes new names/ranges, draws numbers, writes world, gold, plans
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from paperfactory import lint as lint_


def cmd_lint(path: str) -> int:
    problems = lint_.lint_file(path)
    errors = [p for p in problems if p.level == "error"]
    warnings = [p for p in problems if p.level == "warning"]
    for p in problems:
        print(p)
    if errors:
        print(f"\n{len(errors)} error(s), {len(warnings)} warning(s). Fix the errors, then lint again.")
        return 1
    print(f"OK: {path} passes lint" + (f" ({len(warnings)} warning(s))" if warnings else "") + ".")
    return 0


def cmd_solve(path: str) -> int:
    from paperfactory import solve
    from paperfactory.schema import read_yaml
    if cmd_lint(path):
        return 1
    data = read_yaml(Path(path).read_text(encoding="utf-8"))
    sol, outcomes = solve.solve(data)
    for o in outcomes:
        print(f"{'ok  ' if o.ok else 'FAIL'} {o.question} ({o.op}): {o.message}")
    dest = solve.write(sol, outcomes, Path("runs") / str(data["dataset"]))
    print(f"\n{len(sol.studies)} studies, {len(sol.results)} results -> {dest}")
    return 0 if all(o.ok for o in outcomes) else 1


def cmd_write(input_dir: str | None, out: str, writer: str, papers: str | None, toy: bool, cache: str | None,
              seed: int = 7, ignore_world_errors: bool = False) -> int:
    from paperfactory import run
    src = run.TOY if toy else Path(input_dir or "")
    report = run.run(src, Path(out), writer=writer, papers=papers.split(",") if papers else None,
                     cache=Path(cache) if cache else None, seed=seed, ignore_world_errors=ignore_world_errors)
    for w in report.get("world_problems", []):
        print(f"world problem (ignored): {w}")
    for pid, r in report["papers"].items():
        print(f"{pid}: {r['status']}  calls={r['calls']}  words={r['words']}  sections={r['sections']}  "
              f"tables={r['tables']}  repairs={r['repairs']}  places found {r['placements']['found']}/"
              f"{r['placements']['planned']}  problems={len(r['problems'])}")
        for d in r["difficulty"]:
            print(f"   {d['fact']} {d['level']}: {'pass' if d['ok'] else 'FAIL'}  ({d['detail']})")
        for p in r["problems"]:
            print(f"   - [{p['check']}] {p['where']}: {p['message']}")
    print(f"-> {Path(out) / 'report.json'}")
    return 0 if all(r["status"] == "ok" for r in report["papers"].values()) else 1


def cmd_plan_facts(questions: str, out: str, seed: int, cache: str | None, workers: int) -> int:
    from paperfactory.planner.build import build, read_questions
    from paperfactory.planner.propose import SonnetProposer
    outp = Path(out)
    proposer = SonnetProposer(Path(cache) if cache else outp / "cache" / "sonnet.jsonl")
    r = build(read_questions(Path(questions)), outp, seed, proposer, workers=workers)
    print(f"questions {r['questions']}: proposals ok {r['proposals_ok']}, failed {len(r['proposals_failed'])} "
          f"{r['proposals_failed']}, repairs {r['repairs']}")
    print(f"world: {r['questions_in_world']} questions, facts {r['facts']}, papers used {len(r['papers_used'])}, "
          f"gold rows {r['gold_rows']}, names added {r['names_added']}, ranges added {r['ranges_added']}")
    for k, v in r["checks"].items():
        if isinstance(v, list):
            print(f"  check {k}: {'ok' if not v else f'{len(v)} problem(s)'}")
            for x in v[:10]:
                print(f"     - {x}")
        else:
            print(f"  check {k}: {'ok' if v else 'FAILED'}")
    print(f"-> {outp / 'report.json'}")
    return 0 if r["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="paperfactory", description="Made-up Webis-style IR papers with planted facts.")
    sub = ap.add_subparsers(dest="command", required=True)
    for name, help_ in (("lint", "check a question input file"), ("solve", "find facts that make every answer true")):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("input", help="the input file, e.g. src/paperfactory/tests/data/examples/caching-demo.yaml")
    w = sub.add_parser("write", help="write and check the papers of an input folder")
    w.add_argument("input", nargs="?", default=None, help="input folder (see paperfactory.run)")
    w.add_argument("--plan", default=None, help="the fact planner's output folder (same as giving it as input)")
    w.add_argument("--seed", type=int, default=7, help="seed for titles, authors, references, settings sheets")
    w.add_argument("--ignore-world-errors", action="store_true",
                   help="write even if the planner's world fails ir.check_world (listed in the report)")
    w.add_argument("--toy", action="store_true", help="use the toy input in src/paperfactory/tests/data/toy")
    w.add_argument("--out", required=True, help="output folder")
    w.add_argument("--writer", default="fake", choices=["fake", "haiku"], help="fake (no model) or haiku (gateway)")
    w.add_argument("--papers", default=None, help="only these papers, e.g. P1,P2")
    w.add_argument("--cache", default=None, help="model reply cache (default <out>/calls-cache.jsonl)")
    pf = sub.add_parser("plan-facts", help="question-driven fact planner (Sonnet proposes, code checks and draws)")
    pf.add_argument("--questions", required=True, help="questions YAML (a list), e.g. inputs/webis/questions.yaml")
    pf.add_argument("--out", required=True, help="output folder (frozen: rerun with the same seed and cache)")
    pf.add_argument("--seed", type=int, default=7)
    pf.add_argument("--cache", default=None, help="Sonnet reply cache (default <out>/cache/sonnet.jsonl)")
    pf.add_argument("--workers", type=int, default=6, help="parallel Sonnet calls")
    a = ap.parse_args(argv)
    if a.command == "plan-facts":
        return cmd_plan_facts(a.questions, a.out, a.seed, a.cache, a.workers)
    if a.command == "write":
        src = a.plan or a.input
        if not a.toy and not src:
            ap.error("write needs an input folder, --plan or --toy")
        return cmd_write(src, a.out, a.writer, a.papers, a.toy, a.cache, a.seed, a.ignore_world_errors)
    return {"lint": cmd_lint, "solve": cmd_solve}[a.command](a.input)


if __name__ == "__main__":
    sys.exit(main())
