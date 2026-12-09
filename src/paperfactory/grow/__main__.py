"""Command line of the grower.

    python -m paperfactory.grow write --out runs/webis-grow [--fake] [--papers P21,P22] [--workers 6]
    python -m paperfactory.grow export --run runs/webis-grow --domain webis100

`write` builds the world (same seed = same world), writes every paper (Haiku through the Claude CLI, replies cached
in <out>/calls.jsonl; --fake uses plain code sentences and no model) and saves papers/<P>.md, world.json (papers,
tables, figures, lines), facts.jsonl (every number with its character spans) and report.json.
`export` copies the first 20 Webis papers and the grown ones into data/dataset/<domain>/ and the truth into
data/seed/<domain>/ (thesis repo).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from paperfactory.grow import world as world_, write as write_

REPO = Path(__file__).resolve().parents[5]            # the thesis repo (paper-factory is services/paper-factory)
MODEL = "claude-haiku-5-5"


def claude(cache_file: Path, model: str = MODEL, timeout: int = 900):
    """ask(prompt) -> reply text: the Claude CLI without tools, every reply kept in a JSONL cache."""
    lock = threading.Lock()
    cache: dict[str, str] = {}
    if cache_file.exists():
        for line in cache_file.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            cache[r["key"]] = r["reply"]
    stats = {"calls": 0, "hits": 0, "in": 0, "out": 0}

    def ask(prompt: str) -> str:
        key = hashlib.sha256(f"{model}\n{prompt}".encode()).hexdigest()
        with lock:
            if key in cache:
                stats["hits"] += 1
                return cache[key]
        last = ""
        for attempt in range(4):
            with tempfile.TemporaryDirectory(prefix="grow-lm-") as empty:
                try:
                    done = subprocess.run(["claude", "-p", "--model", model, "--tools", "", "--setting-sources", "",
                                           "--strict-mcp-config", "--no-session-persistence", "--output-format", "json"],
                                          input=prompt, capture_output=True, text=True, cwd=empty, timeout=timeout)
                    out = json.loads(done.stdout)
                    if not out.get("is_error"):
                        u = out.get("usage") or {}
                        with lock:
                            cache[key] = out["result"]
                            stats["calls"] += 1
                            stats["in"] += sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                            stats["out"] += u.get("output_tokens") or 0
                            with cache_file.open("a", encoding="utf-8") as fh:
                                fh.write(json.dumps({"key": key, "model": model, "reply": out["result"], "usage": u}, ensure_ascii=False) + "\n")
                        return out["result"]
                    last = str(out.get("result"))[:300]
                except (ValueError, subprocess.TimeoutExpired) as e:
                    last = f"{type(e).__name__}: {e}"[:300]
            time.sleep(10 * (attempt + 1))
        raise RuntimeError(f"claude failed 4 times: {last}")

    ask.stats = stats            # type: ignore[attr-defined]
    return ask


def old_names(more: bool = False) -> tuple[str, ...]:
    """Names of earlier worlds, never reused (`more`: also the entities of webis100, for a new corpus)."""
    out: list[str] = []
    for name in ("webis", "webis100") if more else ("webis",):
        f = REPO / f"data/seed/{name}/world.json"
        if f.exists():
            ents = json.loads(f.read_text(encoding="utf-8"))["entities"]
            out += [e.get("name", "") for e in ents.values()] + (list(ents) if more else [])
    return tuple(out)


def cmd_write(a: argparse.Namespace) -> int:
    out = Path(a.out)
    (out / "papers").mkdir(parents=True, exist_ok=True)
    reqs: tuple[dict, ...] = ()
    if a.requests:
        from paperfactory.grow import request
        reqs = tuple(request.load(Path(a.requests)))
    new = a.variety or bool(reqs)
    w = world_.build(seed=a.seed, lines=a.lines, avoid=old_names(more=new), first=a.first, variety=a.variety, requests=reqs)
    if a.plan_only:
        (out / "world.plan.json").write_text(json.dumps({"lines": w.lines, "papers": w.papers}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"planned {len(w.papers)} papers, {len(w.facts)} facts; requests checked: {[l.get('checked') for l in w.lines if l.get('user')]}")
        return 0
    ask = write_.fake_ask if a.fake else claude(out / "calls.jsonl")
    todo = a.papers.split(",") if a.papers else list(w.papers)
    t0 = time.monotonic()

    def one(pid: str) -> dict:
        r = write_.write_paper(w, pid, ask)
        (out / "papers" / f"{pid}.md").write_text(r.pop("text"), encoding="utf-8")
        print(f"{pid}: calls={r['calls']} words={r['words']} fallback={len(r['fallback'])} unplaced={len(r['unplaced'])}", flush=True)
        return r

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        results = list(pool.map(one, todo))
    keep = set(todo)
    (out / "world.json").write_text(json.dumps({
        "format": "grow-1", "seed": a.seed, "writer": "fake" if a.fake else MODEL, "prompts": write_.VERSION,
        "variety": a.variety, "requests": list(reqs),
        "lines": w.lines, "papers": {k: v for k, v in w.papers.items() if k in keep},
        "tables": {k: v for k, v in w.tables.items() if v["paper"] in keep},
        "figures": {k: v for k, v in w.figures.items() if v["paper"] in keep},
        "entities": w.entities}, ensure_ascii=False, indent=1), encoding="utf-8")
    with (out / "facts.jsonl").open("w", encoding="utf-8") as fh:
        for f in w.facts:
            if f["paper"] in keep:
                fh.write(json.dumps(f, ensure_ascii=False) + "\n")
    rep = {"papers": len(results), "seconds": round(time.monotonic() - t0, 1),
           "calls": sum(r["calls"] for r in results), "model": getattr(ask, "stats", {}),
           "fallback_sections": {r["paper"]: r["fallback"] for r in results if r["fallback"]},
           "unplaced": {r["paper"]: r["unplaced"] for r in results if r["unplaced"]},
           "words": {r["paper"]: r["words"] for r in results}, "logs": {r["paper"]: r["log"] for r in results}}
    (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"papers {len(results)}  calls {rep['calls']}  fallback sections {sum(len(v) for v in rep['fallback_sections'].values())}  "
          f"unplaced numbers {sum(len(v) for v in rep['unplaced'].values())}  {rep['seconds']} s -> {out}")
    return 1 if rep["unplaced"] else 0


def cmd_export(a: argparse.Namespace) -> int:
    run, data = Path(a.run), REPO / "data"
    ds, seed = data / "dataset" / a.domain, data / "seed" / a.domain
    seed.mkdir(parents=True, exist_ok=True)
    n = 0
    for old in [] if a.no_first20 else sorted((data / "dataset" / "webis").glob("P*/paper.md")):
        (ds / old.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(old, ds / old.parent.name / "paper.md")
        n += 1
    for new in sorted((run / "papers").glob("P*.md")):
        (ds / new.stem).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(new, ds / new.stem / "paper.md")
        n += 1
    for name in ("world.json", "facts.jsonl", "report.json"):
        shutil.copyfile(run / name, seed / ("grow-report.json" if name == "report.json" else name))
    if not a.no_first20:
        shutil.copyfile(data / "seed" / "webis" / "facts.jsonl", seed / "facts-first20.jsonl")
    sha = {str(p.relative_to(data)): hashlib.sha256(p.read_bytes()).hexdigest()
           for p in sorted([*ds.glob("P*/paper.md"), *seed.glob("*.json*")]) if p.name != "manifest.json"}
    (seed / "manifest.json").write_text(json.dumps({"format": "grow-1", "papers": n, "first20_from": None if a.no_first20 else "webis",
                                                    "sha256": sha}, indent=1), encoding="utf-8")
    print(f"{n} papers -> {ds}; truth -> {seed}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="paperfactory.grow")
    sub = ap.add_subparsers(dest="cmd", required=True)
    wr = sub.add_parser("write")
    wr.add_argument("--out", required=True)
    wr.add_argument("--fake", action="store_true")
    wr.add_argument("--papers", default="")
    wr.add_argument("--workers", type=int, default=6)
    wr.add_argument("--fresh", action="store_true", help="ignore cached replies of earlier prompt versions (new cache file)")
    wr.add_argument("--seed", type=int, default=11)
    wr.add_argument("--lines", type=int, default=16)
    wr.add_argument("--first", type=int, default=21, help="number of the first paper (P21 in webis100)")
    wr.add_argument("--variety", action="store_true", help="real section layouts; facts also in abstract, intro, related work, conclusion")
    wr.add_argument("--requests", default="", help="folder of user request forms (request.py), one line of 3 papers each")
    wr.add_argument("--plan-only", action="store_true", help="build and check the world, write nothing")
    ex = sub.add_parser("export")
    ex.add_argument("--run", required=True)
    ex.add_argument("--domain", default="webis100")
    ex.add_argument("--no-first20", action="store_true", help="only the grown papers, not the 20 earlier Webis ones")
    ge = sub.add_parser("general")
    ge.add_argument("--run", required=True)
    ge.add_argument("--out", required=True)
    qs = sub.add_parser("questions")
    qs.add_argument("--run", required=True)
    qs.add_argument("--out", required=True)
    ca = sub.add_parser("check-authored")
    ca.add_argument("--seed-dir", required=True)
    ca.add_argument("--file", required=True)
    ca.add_argument("--out", default="")
    ca.add_argument("--name", default="test")
    a = ap.parse_args()
    if a.cmd == "check-authored":
        from paperfactory.grow import authored
        return authored.check_file(Path(a.seed_dir), Path(a.file), Path(a.out) if a.out else None, a.name)
    if a.cmd == "general":
        from paperfactory.grow import general
        print(json.dumps(general.save(Path(a.run), Path(a.out)), indent=1))
        return 0
    if a.cmd == "questions":
        from paperfactory.grow import questions
        print(questions.save(Path(a.run), Path(a.out)))
        return 0
    return cmd_write(a) if a.cmd == "write" else cmd_export(a)


if __name__ == "__main__":
    sys.exit(main())
