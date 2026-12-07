"""Webis pack: what 100 real Webis papers look like, measured by code (7 Dec 2026; plan phase 2).

Files (forms_synthetic.jsonl: made-up cards for comparison/user_study/notebook, checked by check_synthetic_card; shapes: docs/design/paper-generation/contract.md, "Pack files from B"; deviations: CONTRACT-NOTES.md):
forms.jsonl, donors.json, catalogue.json, vocab.json, ranges.jsonl (DRAFT, real values as evidence only),
references.jsonl, lengths.json, extract-report.json. Rebuilt by build.py from the PDFs; Aditya's review list:
REVIEW.md.

    from paperfactory.packs.webis import load_pack
    pack = load_pack()          # dict of all files, validated; ValueError lists every problem
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
KINDS = {"intro", "related", "method", "setup", "results", "discussion", "limitations", "conclusion", "collection",
         "analysis", "other"}
TYPES = {"method", "collection", "other"}
CATALOGUE_KEYS = [f"M{i}" for i in range(1, 7)] + [f"C{i}" for i in range(1, 8)]
VOCAB_KEYS = ("datasets", "measures", "baselines", "encoders", "tests")


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _need(obj: dict[str, Any], keys: tuple[str, ...], where: str, errors: list[str]) -> bool:
    missing = [k for k in keys if k not in obj]
    if missing:
        errors.append(f"{where}: missing {', '.join(missing)}")
    return not missing


SYNTHETIC_TYPES = {"comparison", "user_study", "notebook"}
MIN_KIND_N = 10  # kinds with fewer real sections than this have no trustworthy percentiles
FALLBACK_SHARE = (0.02, 0.5)


def real_bounds(forms: list[dict[str, Any]]) -> dict[str, Any]:
    """p5-p95 of section share per kind, and of tables/equations per paper, over real method+collection cards."""
    def pct(vals: list[float], q: float) -> float:
        v = sorted(vals)
        pos = (len(v) - 1) * q
        lo = int(pos)
        hi = min(lo + 1, len(v) - 1)
        return v[lo] + (v[hi] - v[lo]) * (pos - lo)
    real = [c for c in forms if c.get("type") in ("method", "collection")]
    by_kind: dict[str, list[float]] = {}
    for c in real:
        for s in c["sections"]:
            by_kind.setdefault(s["kind"], []).append(s["share"])
    shares = {k: (pct(v, 0.05), pct(v, 0.95)) if len(v) >= MIN_KIND_N else FALLBACK_SHARE for k, v in by_kind.items()}
    tables = [c["tables"] for c in real]
    eqs = [c["equations"] for c in real]
    return {"shares": shares, "tables": (pct(tables, 0.05), pct(tables, 0.95)),
            "equations": (pct(eqs, 0.05), pct(eqs, 0.95))}


def check_synthetic_card(card: dict[str, Any], bounds: dict[str, Any]) -> list[str]:
    """Plain-word problems with one synthetic form card; empty list = fine."""
    where = f"forms_synthetic.jsonl {card.get('id')}"
    errors: list[str] = []
    if not _need(card, ("format", "id", "type", "origin", "sections", "pages", "tables", "equations", "algorithm",
                        "checked"), where, errors):
        return errors
    if card["format"] != "form-1":
        errors.append(f"{where}: format is {card['format']}, not form-1")
    if card["type"] not in SYNTHETIC_TYPES:
        errors.append(f"{where}: type {card['type']} is not one of {sorted(SYNTHETIC_TYPES)}")
    if card["origin"] != "synthetic":
        errors.append(f"{where}: origin must be synthetic")
    secs = card["sections"]
    if not secs:
        return [*errors, f"{where}: no sections"]
    for s in secs:
        if s.get("kind") not in KINDS or not isinstance(s.get("title"), str) \
                or not isinstance(s.get("share"), (int, float)):
            errors.append(f"{where}: a section has unknown kind or lacks title or share")
            return errors
    total = sum(s["share"] for s in secs)
    if abs(total - 1) > 0.01:
        errors.append(f"{where}: shares add up to {total:.3f}, not 1 (+-0.01)")
    if secs[0]["kind"] != "intro":
        errors.append(f"{where}: first section is not intro")
    if secs[-1]["kind"] != "conclusion":
        errors.append(f"{where}: last section is not conclusion")
    if not any(s["kind"] in ("results", "analysis") for s in secs):
        errors.append(f"{where}: no results or analysis section")
    for s in secs:
        lo, hi = bounds["shares"].get(s["kind"], FALLBACK_SHARE)
        if not lo - 1e-9 <= s["share"] <= hi + 1e-9:
            errors.append(f"{where}: {s['kind']} section '{s['title']}' share {s['share']} outside {lo:.3f}-{hi:.3f}")
    for key in ("tables", "equations"):
        lo, hi = bounds[key]
        if not lo - 1e-9 <= card[key] <= hi + 1e-9:
            errors.append(f"{where}: {key} {card[key]} outside {lo:.1f}-{hi:.1f}")
    return errors


def validate(pack: dict[str, Any]) -> list[str]:
    """Plain-word problems with the pack; empty list = fine."""
    errors: list[str] = []
    ids = set()
    for c in pack["forms"]:
        where = f"forms.jsonl {c.get('id')}"
        if not _need(c, ("format", "id", "type", "sections", "pages", "tables", "equations", "algorithm", "checked"),
                     where, errors):
            continue
        ids.add(c["id"])
        if c["format"] != "form-1":
            errors.append(f"{where}: format is {c['format']}, not form-1")
        if c["type"] not in TYPES:
            errors.append(f"{where}: type {c['type']} is not one of {sorted(TYPES)}")
        if not c["sections"]:
            errors.append(f"{where}: no sections")
        for s in c["sections"]:
            if s.get("kind") not in KINDS:
                errors.append(f"{where}: section kind {s.get('kind')} unknown")
            if not isinstance(s.get("title"), str) or not isinstance(s.get("share"), (int, float)):
                errors.append(f"{where}: a section lacks title or share")
        total = sum(s.get("share", 0) for s in c["sections"])
        if c["sections"] and abs(total - 1) > 0.02:
            errors.append(f"{where}: shares add up to {total:.3f}, not 1")
    synthetic = pack.get("forms_synthetic", [])
    if synthetic:
        bounds = real_bounds(pack["forms"])
        for c in synthetic:
            errors.extend(check_synthetic_card(c, bounds))
    donors = pack["donors"]
    # Aditya trimmed the lists by hand; each type needs at least one donor per paper of that type (14 + 6).
    for t, need in (("method", 14), ("collection", 6)):
        lst = donors.get(t, [])
        if len(lst) < need:
            errors.append(f"donors.json: only {len(lst)} {t} donors (need at least {need})")
        if len(set(lst)) != len(lst):
            errors.append(f"donors.json: {t} list repeats a paper")
        for d in lst:
            if d not in ids:
                errors.append(f"donors.json: {t} donor {d} has no form card")
            elif t not in donors.get("reasons", {}).get(d, {}):
                errors.append(f"donors.json: {t} donor {d} has no reason")
    cat = pack["catalogue"]
    for k in CATALOGUE_KEYS:
        e = cat.get(k)
        if e is None:
            errors.append(f"catalogue.json: {k} missing")
            continue
        _need(e, ("name", "type", "columns_pattern", "row_kinds", "caption_patterns", "facts_needed"),
              f"catalogue.json {k}", errors)
        for ex in e.get("caption_patterns", []):
            if not {"source", "caption"} <= set(ex) or ex["source"] not in ids:
                errors.append(f"catalogue.json {k}: caption example without a known source paper")
    for k in VOCAB_KEYS:
        lst = pack["vocab"].get(k)
        if not lst:
            errors.append(f"vocab.json: {k} empty or missing")
            continue
        for v in lst:
            _need(v, ("name", "aliases", "kind"), f"vocab.json {k} {v.get('name')}", errors)
    for r in pack["ranges"]:
        where = f"ranges.jsonl {r.get('dataset')} x {r.get('measure')}"
        if not _need(r, ("dataset", "measure", "low", "high", "n", "sources", "checked"), where, errors):
            continue
        if r["low"] > r["high"]:
            errors.append(f"{where}: low above high")
        if not r["sources"] or any(not {"paper", "value", "page"} <= set(s) for s in r["sources"]):
            errors.append(f"{where}: sources need paper, value and page")
    seen = set()
    for r in pack["references"]:
        if not _need(r, ("id", "authors", "year", "title", "venue", "source_paper"), f"references.jsonl {r.get('id')}",
                     errors):
            continue
        if r["id"] in seen:
            errors.append(f"references.jsonl: id {r['id']} twice")
        seen.add(r["id"])
    lengths = pack["lengths"]
    if not {"shares", "realism"} <= set(lengths):
        errors.append("lengths.json: needs shares and realism")
    else:
        for k in ("words", "tables", "equations", "references"):
            if not {"median", "p5", "p95"} <= set(lengths["realism"].get("all", {}).get(k, {})):
                errors.append(f"lengths.json: realism.all.{k} needs median, p5, p95")
    return errors


def load_pack(folder: Path = HERE, check: bool = True) -> dict[str, Any]:
    """All pack files as one dict: forms (list), donors, catalogue, vocab, ranges (list), references (list),
    lengths, report. check=True raises ValueError listing every problem."""
    synth = folder / "forms_synthetic.jsonl"
    pack = {"forms": _jsonl(folder / "forms.jsonl"),
            "forms_synthetic": _jsonl(synth) if synth.exists() else [],
            "donors": json.loads((folder / "donors.json").read_text(encoding="utf-8")),
            "catalogue": json.loads((folder / "catalogue.json").read_text(encoding="utf-8")),
            "vocab": json.loads((folder / "vocab.json").read_text(encoding="utf-8")),
            "ranges": _jsonl(folder / "ranges.jsonl"),
            "references": _jsonl(folder / "references.jsonl"),
            "lengths": json.loads((folder / "lengths.json").read_text(encoding="utf-8")),
            "report": json.loads((folder / "extract-report.json").read_text(encoding="utf-8"))}
    if check:
        errors = validate(pack)
        if errors:
            raise ValueError("Webis pack problems:\n- " + "\n- ".join(errors))
    return pack
