"""Deterministic release audit of a generated collection (no model calls, read-only).

    uv run python -m paperfactory.kgbench.audit <run_dir> [--json out.json] [--md out.md]

Checks (each returns {"name", "status": "pass"|"fail", "items": [offending items], "notes": [...]}):
  1 public_clean      public/ holds only papers, questions, README; no private ids, fields, gold or prompt text
  2 private_complete  private/ holds idea, study, briefs, gold, ledger, validation, manifest (+ model, prompts,
                      costs, document hashes)
  3 ledger_spans      every evidence record matches the current public paper (hash, quote span, passage id)
  4 gold_sets         every gold evidence set: valid refs, inner AND / outer OR shape, citation fidelity both papers
  5 synthetic_labels  papers labelled synthetic; no DOI / arXiv / ISBN look-alikes
  6 release_rules     released questions have gold; review_queue not released; rejected items kept privately
  7 citation_integrity no paper names a later paper, a wrong title/year for a collection paper, or a later year
  8 paper_integrity   no paper keeps a material defect that the bounded repairs left open (private/integrity.json,
                      `remaining`); minor issues that were accepted are a note. A failing collection is a development
                      artifact, not a verified benchmark
Exit code 1 when any check fails.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from paperfactory.kgbench import papers as P
from paperfactory.kgbench.benchmark import fidelity_problems, private_id_hits, private_ids
from paperfactory.kgbench.llm import sha
from paperfactory.kgbench.validation import PUBLIC_FIELDS, check_public

PROMPTS = Path(__file__).parent / "prompts"
NGRAM = 12                                  # words: shortest verbatim gold / prompt overlap that counts as a leak
REQUIRED_PRIVATE = ("idea", "study", "briefs", "gold", "ledger", "validation", "manifest")
# Extra id shapes that must never appear in any public file (proposition ids, knowledge ids, evidence refs).
EXTRA_IDS = (r"\bAP\d+\b", r"\bK\d{2,}\b", r"\bE\d{3}\b", r"\bPaper[A-Z]:P\d+")
FAKE_REFS = {"doi": r"\b10\.\d{4,9}/[^\s)\]>,;]+", "arxiv": r"\barXiv:\s?\d{4}\.\d{4,5}|\b\d{4}\.\d{4,5}v\d\b",
             "isbn": r"\bISBN(?:-1[03])?:?\s*[\dXx][\dXx -]{8,16}"}


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _res(name: str, items: list, notes: list | None = None) -> dict:
    return {"name": name, "status": "fail" if items else "pass", "items": items, "notes": notes or []}


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _grams(words: list[str]) -> set[tuple]:
    return {tuple(words[i:i + NGRAM]) for i in range(len(words) - NGRAM + 1)}


def _public_files(pub: Path) -> dict[str, str]:
    return {str(p.relative_to(pub)): p.read_text(encoding="utf-8", errors="replace")
            for p in sorted(pub.rglob("*")) if p.is_file()}


def _kind(run: Path, manifest: dict | None) -> str:
    return "curated fixture" if (manifest or {}).get("curated_fixture") or "curated_fixture" in str(run) else "automatic"


def _prompt_texts() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(PROMPTS.glob("*.md"))}


# ---------------------------------------------------------------- 1

def check_public_clean(run: Path, gold: list, ledger: dict | None, study: dict | None, prompts: dict | None = None) -> dict:
    pub, items, notes = run / "public", [], []
    if not pub.is_dir():
        return _res("public_clean", ["public/ is missing"])
    files = _public_files(pub)
    for rel in files:
        top = rel.split("/")[0]
        if rel not in ("README.md", "questions.json") and top != "papers":
            items.append(f"unexpected public file {rel}")
        elif top == "papers" and not rel.endswith(".md"):
            items.append(f"unexpected file in papers/: {rel}")
    items += [f"check_public: {m}" for m in check_public(pub, gold)]
    # id shapes in questions, README (never legitimate there) and papers (only id shapes, not ordinary words)
    for rel, text in files.items():
        for pat in EXTRA_IDS:
            if m := re.search(pat, text):
                items.append(f"{rel} contains id {m.group()!r}")
        if rel == "README.md":
            for pat in PUBLIC_FIELDS:
                if m := re.search(pat, text):
                    items.append(f"{rel} contains gold field word {m.group()!r}")
    qtext = "\n".join(t for r, t in files.items() if not r.startswith("papers/"))
    if ledger is not None:
        ids = private_ids(study, ledger)
        if hits := private_id_hits(qtext, ids):
            items.append(f"questions/README contain private ids {hits}")
    # verbatim gold (>= 12 words) outside the papers; inside the papers it is expected (gold is paraphrase of them)
    qg = _grams(_words(qtext))
    pg = _grams(_words("\n".join(t for r, t in files.items() if r.startswith("papers/"))))
    in_papers = 0
    for g in gold:
        for label, t in [("reference_answer", g.get("reference_answer") or "")] + [
                (p.get("id", "?"), p.get("meaning", "")) for p in g.get("required_propositions", [])]:
            gg = _grams(_words(t))
            if gg & qg:
                items.append(f"gold {g.get('question_id')}/{label}: >= {NGRAM}-word substring in questions/README")
            elif gg & pg:
                in_papers += 1
    if in_papers:
        notes.append(f"{in_papers} gold texts share a >= {NGRAM}-word run with a paper (expected: gold quotes the "
                     "papers; not counted as a failure)")
    prompts = _prompt_texts() if prompts is None else prompts
    allg = _grams(_words("\n".join(files.values())))
    for name, t in prompts.items():
        if _grams(_words(t)) & allg:
            items.append(f"public text shares a >= {NGRAM}-word run with prompt {name}")
    return _res("public_clean", items, notes)


# ---------------------------------------------------------------- 2

def check_private_complete(run: Path) -> dict:
    priv, items, notes = run / "private", [], []
    if not priv.is_dir():
        return _res("private_complete", ["private/ is missing"])
    man = _load(priv / "manifest.json") or {}
    curated = _kind(run, man) == "curated fixture"
    for n in REQUIRED_PRIVATE:
        if not (priv / f"{n}.json").exists():
            if n == "idea" and curated:
                notes.append("idea.json absent: curated fixture has no research idea (accepted)")
            else:
                items.append(f"missing private/{n}.json")
    for k in ("model", "prompts"):
        if not man.get(k):
            items.append(f"manifest lacks {k}")
    if not (man.get("usage_total") or man.get("usage_by_stage")):
        items.append("manifest lacks costs (usage_total / usage_by_stage)")
    if not (man.get("documents") or (_load(priv / "ledger.json") or {}).get("documents")):
        items.append("no document hashes (manifest.documents or ledger.documents)")
    if man.get("status") not in (None, "ok"):
        notes.append(f"manifest status is {man.get('status')!r}")
    return _res("private_complete", items, notes)


# ---------------------------------------------------------------- 3

def _paper_texts(run: Path, ledger: dict) -> dict[str, str | None]:
    out = {}
    for pid, d in (ledger.get("documents") or {}).items():
        f = run / d["file"] if isinstance(d, dict) and d.get("file") else None
        out[pid] = f.read_text(encoding="utf-8") if f and f.exists() else None
    return out


def check_ledger_spans(run: Path, ledger: dict | None) -> dict:
    if ledger is None:
        return _res("ledger_spans", ["private/ledger.json is missing"])
    items, texts = [], _paper_texts(run, ledger)
    docs, spans = ledger.get("documents") or {}, {}
    for pid, md in texts.items():
        if md is None:
            items.append(f"{pid}: public paper file missing ({docs[pid].get('file') if isinstance(docs[pid], dict) else '?'})")
            continue
        if sha(md) != docs[pid].get("sha256"):
            items.append(f"{pid}: public text sha256 differs from ledger")
        if P.doc_version(md) != docs[pid].get("version"):
            items.append(f"{pid}: doc_version differs from ledger")
        spans[pid] = {x["id"]: x for x in P.passages(md)}
    for e in ledger.get("evidence", []):
        pid, eid, md = e.get("paper_id"), e.get("id"), texts.get(e.get("paper_id"))
        if md is None:
            items.append(f"{eid}: paper {pid} unavailable")
            continue
        if e.get("sha256") != sha(md) or e.get("doc_version") != P.doc_version(md):
            items.append(f"{eid}: doc_version/sha does not match the current {pid}")
        a, b = e.get("start"), e.get("end")
        if not (isinstance(a, int) and isinstance(b, int)) or md[a:b] != e.get("quote"):
            items.append(f"{eid}: text[start:end] != quote")
            continue
        p = spans.get(pid, {}).get(e.get("passage"))
        if p is None:
            items.append(f"{eid}: passage {e.get('passage')} does not exist in {pid}")
        elif not (p["start"] <= a and b <= p["end"]):
            items.append(f"{eid}: passage {e['passage']} spans [{p['start']},{p['end']}), quote at [{a},{b})")
    return _res("ledger_spans", items, [f"{len(ledger.get('evidence', []))} evidence records, {len(texts)} papers"])


# ---------------------------------------------------------------- 4

def _set_problems(sets, ev: dict) -> list[str]:
    if not isinstance(sets, list) or not sets:
        return ["evidence_sets empty or not a list"]
    f, seen = [], set()
    for s in sets:
        if not (isinstance(s, list) and s and all(isinstance(i, str) for i in s)):
            f.append(f"inner set {s!r} must be a non-empty list of ids")
            continue
        if len(set(s)) != len(s):
            f.append(f"inner set {s} repeats an id")
        if tuple(sorted(s)) in seen:
            f.append(f"duplicate alternative {s}")
        seen.add(tuple(sorted(s)))
        f += [f"unknown evidence ref {i}" for i in s if i not in ev]
    return f


def check_gold_sets(gold: list | None, ledger: dict | None) -> dict:
    if gold is None or ledger is None:
        return _res("gold_sets", ["gold.json or ledger.json is missing"])
    ev, items = {e["id"]: e for e in ledger.get("evidence", [])}, []
    for g in gold:
        q = g.get("question_id")
        props = g.get("required_propositions") or []
        if not props:
            items.append(f"{q}: no required_propositions")
        for p in props:
            items += [f"{q}/{p.get('id')}: {m}" for m in _set_problems(p.get("evidence_sets"), ev)]
        for k in ("essential_qualifications", "optional_context"):
            for n, it in enumerate(g.get(k) or []):
                items += [f"{q}/{k}[{n}]: {m}" for m in _set_problems(it.get("evidence_sets"), ev)]
        if g.get("category") == "citation_fidelity" or (g.get("citing_paper") or g.get("cited_paper")):
            citing, cited = g.get("citing_paper"), g.get("cited_paper")
            if not (citing and cited):
                items.append(f"{q}: citation_fidelity gold names no citing_paper/cited_paper")
            elif not any(_set_problems(p.get("evidence_sets"), ev) for p in props):
                items += [f"{q}: {m}" for m in fidelity_problems(props, citing, cited,
                                                                lambda i: ev[i]["paper_id"] if i in ev else "")]
    return _res("gold_sets", items, [f"{len(gold)} gold entries"])


# ---------------------------------------------------------------- 5

def check_synthetic(run: Path) -> dict:
    pub, items, notes = run / "public", [], []
    files = sorted((pub / "papers").glob("*.md")) if pub.is_dir() else []
    if not files:
        items.append("no public papers")
    for f in files:
        t = f.read_text(encoding="utf-8")
        if not t.rstrip().endswith(P.NOTICE):
            items.append(f"{f.name}: no synthetic notice at the end")
        for kind, pat in FAKE_REFS.items():
            if m := re.search(pat, t):
                items.append(f"{f.name}: looks like a real {kind}: {m.group()!r}")
    readme = (pub / "README.md").read_text(encoding="utf-8") if (pub / "README.md").exists() else ""
    if not re.search(r"synthetic|made-up|curated", readme, re.I):
        notes.append("public README does not say the papers are synthetic")
    return _res("synthetic_labels", items, notes)


# ---------------------------------------------------------------- 6

def check_release(run: Path, gold: list | None) -> dict:
    priv, pub, items, notes = run / "private", run / "public", [], []
    qs, val, rq = _load(pub / "questions.json"), _load(priv / "validated.json"), _load(priv / "review_queue.json")
    if qs is None:
        return _res("release_rules", ["public/questions.json is missing"])
    gids = {g["question_id"] for g in gold or []}
    released = [q["id"] for q in qs]
    items += [f"{i}: released without gold" for i in released if i not in gids]
    if len(set(released)) != len(released):
        items.append("duplicate released question ids")
    if val is None:
        items.append("private/validated.json is missing (cannot check statuses)")
    else:
        status = {q["id"]: q.get("status") for q in val["questions"]}
        items += [f"{i}: released but status is {status.get(i)!r}" for i in released if status.get(i) != "kept"]
        kept = {i for i, s in status.items() if s == "kept"}
        if unreleased := sorted(kept - set(released)):    # selection cap (n_questions), not a leak: a note
            notes.append(f"{len(unreleased)} questions have status kept but were not released: {unreleased}")
        rej = [q for q in val["questions"] if q.get("status") == "rejected"]
        items += [f"{q['id']}: rejected without reasons" for q in rej if not q.get("reasons")]
        vgold = {g.get("question_id") for g in val.get("gold", [])}
        notes.append(f"{len(rej)} rejected items preserved in validated.json ({sum(q['id'] in vgold for q in rej)} with gold)")
    if rq is None:
        items.append("private/review_queue.json is missing")
    else:
        items += [f"{x.get('question_id')}: in review_queue but released" for x in rq if x.get("question_id") in released]
        notes.append(f"{len(rq)} review_queue items, none released" if not any(x.get("question_id") in released for x in rq)
                     else f"{len(rq)} review_queue items")
    return _res("release_rules", items, notes)


# ---------------------------------------------------------------- 7

def check_citations(run: Path, ledger: dict | None, study: dict | None) -> dict:
    """No citation to the future and no wrong title/year for a cited paper (shared check `papers.check_citations`)."""
    if not study or not study.get("papers") or not ledger:
        return _res("citation_integrity", [], ["no study or ledger: not checked"])
    items, texts = [], _paper_texts(run, ledger)
    by = {p["id"]: p for p in study["papers"]}
    for pid, md in texts.items():
        if md is None or pid not in by:
            continue
        ids = set(by[pid].get("cites") or []) | {l["to"] for l in study.get("links") or [] if l.get("from") == pid}
        cited = [by[c]["title"] for c in ids if c in by]
        items += [f"{pid}: {f}" for f in P.check_citations(md, by[pid], study["papers"], cited)]
    return _res("citation_integrity", items, [f"{len(texts)} papers checked"])


# ---------------------------------------------------------------- 8

def check_paper_integrity(run: Path) -> dict:
    """The release gate of the integrity stage: material defects left open make the collection development-only."""
    report = _load(run / "private" / "integrity.json")
    if report is None:
        return _res("paper_integrity", [], ["no private/integrity.json (curated or older run): not checked"])
    items = [f"{pid}: unresolved material defect {x}" for pid, r in report.items() for x in r.get("remaining") or []]
    minor = sum(len(r.get("minor") or []) for r in report.values())
    return _res("paper_integrity", items, [f"{len(report)} papers; {minor} minor issues recorded and accepted"])


# ---------------------------------------------------------------- driver

def audit(run_dir: str | Path) -> dict:
    run = Path(run_dir)
    priv = run / "private"
    gold, ledger, study = _load(priv / "gold.json"), _load(priv / "ledger.json"), _load(priv / "study.json")
    man = _load(priv / "manifest.json")
    checks = [check_public_clean(run, gold or [], ledger, study), check_private_complete(run),
              check_ledger_spans(run, ledger), check_gold_sets(gold, ledger), check_synthetic(run),
              check_release(run, gold), check_citations(run, ledger, study), check_paper_integrity(run)]
    return {"run": str(run), "kind": _kind(run, man), "passed": all(c["status"] == "pass" for c in checks),
            "checks": checks}


def to_markdown(results: list[dict]) -> str:
    out = ["# Leakage and release audit", "", "Deterministic audit (`paperfactory.kgbench.audit`, no model calls, read-only).",
           "", "| run | kind | " + " | ".join(c["name"] for c in results[0]["checks"]) + " |" if results else "",
           "|---|---|" + "---|" * (len(results[0]["checks"]) if results else 0)]
    for r in results:
        out.append(f"| {r['run']} | {r['kind']} | " + " | ".join(c["status"] for c in r["checks"]) + " |")
    for r in results:
        out += ["", f"## {r['run']} ({r['kind']}): {'PASS' if r['passed'] else 'FAIL'}"]
        for c in r["checks"]:
            out.append(f"- **{c['name']}**: {c['status']}")
            out += [f"  - note: {n}" for n in c["notes"]]
            out += [f"  - offending: {i}" for i in c["items"][:15]]
            if len(c["items"]) > 15:
                out.append(f"  - ... and {len(c['items']) - 15} more")
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", nargs="+")
    ap.add_argument("--json", help="write the full result here")
    ap.add_argument("--md", help="write a markdown report here")
    a = ap.parse_args()
    results = [audit(d) for d in a.run_dir]
    for r in results:
        print(f"{r['run']} [{r['kind']}]: {'PASS' if r['passed'] else 'FAIL'}")
        for c in r["checks"]:
            print(f"  {c['status'].upper():4} {c['name']}" + "".join(f"\n       - {i}" for i in c["items"][:10]))
    if a.json:
        Path(a.json).write_text(json.dumps(results if len(results) > 1 else results[0], indent=1), encoding="utf-8")
    if a.md:
        Path(a.md).parent.mkdir(parents=True, exist_ok=True)
        Path(a.md).write_text(to_markdown(results), encoding="utf-8")
    raise SystemExit(0 if all(r["passed"] for r in results) else 1)


if __name__ == "__main__":
    main()
