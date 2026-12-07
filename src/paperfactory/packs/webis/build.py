"""Build the Webis pack files from the 100 Webis PDFs, by code only (7 Dec 2026; plan phase 2).

Inputs: the corpus folder (pdfs/, manifest.jsonl) and a text cache folder outside the pack (extracted page texts,
paperfactory.webis_extract). Outputs, next to this file (shapes: docs/design/paper-generation/contract.md):

    forms.jsonl       one form card per paper (section order, kinds, length shares)
    donors.json       ~25 candidate donors per paper type, with the reason code chose each
    catalogue.json    tables M1-M6, C1-C7 with real caption examples
    vocab.json        datasets, measures, baselines, encoders, significance tests, with counts
    ranges.jsonl      DRAFT value ranges per dataset x measure, with source paper and page (for Aditya to check)
    references.jsonl  reference pool from the papers' reference lists, deduplicated
    lengths.json      section length shares per kind and type; realism counts per paper with p5 / p95
    extract-report.json  per-paper parse results and problems (what REVIEW.md lists)

PDF text is untrusted data. Run with `python -I` and paths as arguments:

    python -I src/paperfactory/packs/webis/build.py <corpus_dir> <text_cache_dir>
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from paperfactory import webis_extract as wx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))       # sibling data modules (this folder is not importable as a package yet)
import catalogue_spec  # noqa: E402
import vocab_patterns  # noqa: E402

KINDS = ["intro", "related", "method", "setup", "results", "discussion", "limitations", "conclusion", "collection",
         "analysis", "other"]


# ---------------------------------------------------------------------------------------------- section kinds

def kind_of(title: str) -> str | None:
    """Kind of a section by its heading words; None = topical heading (decided by position, see section_kinds)."""
    t = title.lower()
    if re.search(r"introduction|motivation", t):
        return "intro"
    if re.search(r"related work|background|prior work|literature|preliminaries|state of the art", t):
        return "related"
    if re.search(r"conclusion|concluding|future work|outlook|summary of finding", t):
        return "conclusion"
    if re.search(r"result|experiment|evaluation", t) and not t.startswith("discussion"):
        if re.search(r"setup|set-up|design|methodology|settings", t):
            return "setup"
        return "results"
    if re.search(r"discussion|implication|lessons|perspective|practical consideration", t):
        return "discussion"
    if re.search(r"limitation|threats to validity", t):
        return "limitations"
    if re.search(r"ethic|broader impact|bibliograph", t):
        return "other"
    if re.search(r"setup|set-up|experimental design|implementation|user study|study design", t):
        return "setup"
    if re.search(r"analys|ablation|insight|case study|qualitative|error", t):
        return "analysis"
    if re.search(r"corpus|corpora|collection|dataset|data set|\bdata\b|benchmark|annotation|assessment|judgment|"
                 r"query log|crowdsourc|webis-", t):
        return "collection"
    if re.search(r"method|approach|model|framework|architecture|pipeline|algorithm|system|task|problem", t):
        return "method"
    return None


def section_kinds(sections: list[dict[str, Any]], paper_type: str) -> list[str]:
    """Kinds for all sections. A topical heading before the first results/setup section is the paper's own part
    (method, or collection in a collection paper); after it, analysis."""
    kinds = [kind_of(s["title"]) for s in sections]
    first_eval = next((i for i, k in enumerate(kinds) if k in ("results", "setup")), len(kinds))
    out = []
    for i, k in enumerate(kinds):
        if k is None:
            k = ("collection" if paper_type == "collection" else "method") if i < first_eval else "analysis"
        if k == "collection" and paper_type == "method" and i < first_eval:
            k = "setup" if re.search(r"(?i)\bdata\b|dataset", sections[i]["title"]) else "method"
        out.append(k)
    return out


# ---------------------------------------------------------------------------------------------- paper type

def caption_class(text: str) -> str | None:
    """Catalogue key of a table caption, judged on its first sentence (later lines may be running text)."""
    m = re.match(r"(.+?[.!?])(?:\s|$)", text)
    text = m.group(1) if m and len(m.group(1)) > 15 else text
    for key in catalogue_spec.ORDER:
        if re.search(catalogue_spec.SPEC[key]["match"], text, re.I):
            return key
    return None


COLLECTION_TITLE = re.compile(r"(?i)\b(corpus|corpora|test collection|collection|dataset|data set|benchmark|"
                              r"query log|resource)\b")
METHOD_ABSTRACT = re.compile(r"(?i)\bwe (?:propose|present|introduce|develop)\b(?![^.]{0,60}\b(?:corpus|collection|"
                             r"dataset|benchmark|study|survey|perspective)\b)|\bour (?:approach|model|method)\b|"
                             r"\boutperform")


def paper_type(meta: dict[str, Any], parsed: dict[str, Any], abstract: str) -> tuple[str, str]:
    """method | collection | other, and the plain reason. Signals: title words, section headings, table captions,
    abstract phrases."""
    title = meta.get("title", "")
    heads = " ".join(s["title"] for s in parsed["sections"])
    caps = [caption_class(c["text"]) for c in parsed["captions"] if c["kind"] == "table" and c["in_body"]]
    c_score, m_score, why_c, why_m = 0, 0, [], []
    if COLLECTION_TITLE.search(title):
        c_score += 2
        why_c.append(f"title names a {COLLECTION_TITLE.search(title).group(1).lower()}")
    if re.search(r"(?i)(corpus|collection|dataset|benchmark|query log)\b.{0,30}(construction|acquisition|creation|"
                 r"building|statistics)|(?:constructing|creating|building|mining) (?:a|the)|the webis|webis-\w", heads):
        c_score += 1
        why_c.append("a heading builds or describes a collection")
    if sum(1 for c in caps if c in ("C1", "C3", "C4")) >= 1:
        c_score += 1
        why_c.append("collection-style tables (statistics, agreement or label distribution)")
    n_res = sum(1 for c in caps if c in ("M1", "M2", "M3", "M5", "C5"))
    if n_res >= 1:
        m_score += 1
        why_m.append(f"{n_res} results-style table(s)")
    if any(k in ("results", "setup") for k in (kind_of(s["title"]) for s in parsed["sections"])):
        m_score += 1
        why_m.append("an experiments/results section")
    if METHOD_ABSTRACT.search(abstract) or re.search(r"(?i)\b(approach|model|method|ranker|encoder|re-?ranking|"
                                                     r"distillation|pruning|retrieval)\b", title):
        m_score += 1
        why_m.append("title or abstract proposes an approach")
    if any(c == "M2" for c in caps):
        m_score += 1
        why_m.append("an ablation table")
    if c_score >= 2 and c_score >= m_score - 1:
        return "collection", "; ".join(why_c)
    if m_score >= 3:
        return "method", "; ".join(why_m)
    return "other", f"neither clearly: collection signals {c_score} ({'; '.join(why_c) or 'none'}), " \
                    f"method signals {m_score} ({'; '.join(why_m) or 'none'})"


# ---------------------------------------------------------------------------------------------- helpers

def pct(xs: list[float], q: float) -> float:
    """Percentile by linear interpolation (q in 0..100)."""
    s = sorted(xs)
    if not s:
        return float("nan")
    pos = (len(s) - 1) * q / 100
    lo, hi = int(pos), min(int(pos) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def summary(xs: list[float], digits: int = 3) -> dict[str, Any]:
    return {"n": len(xs), "median": round(statistics.median(xs), digits) if xs else None,
            "p5": round(pct(xs, 5), digits) if xs else None, "p95": round(pct(xs, 95), digits) if xs else None}


def first_sentence(text: str, limit: int = 220) -> str:
    m = re.match(r"(.+?[.!?])(?:\s|$)", text)
    s = m.group(1) if m and len(m.group(1)) > 15 else text
    return s[:limit].rstrip() + ("..." if len(s) > limit else "")


def abstract_of(lines: list[tuple[int, str]], body_start: int) -> str:
    text = " ".join(t for _, t in lines[:body_start])
    m = re.search(r"(?i)abstract", text)
    return text[m.end():] if m else text


def count_names(patterns: dict[str, tuple[str, str]], texts: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for name, (rx, kind) in patterns.items():
        r = re.compile(rx)
        per = {pid: len(r.findall(t)) for pid, t in texts.items()}
        papers = sorted(p for p, n in per.items() if n)
        if papers:
            out.append({"name": name, "aliases": [rx], "kind": kind, "papers": len(papers),
                        "mentions": sum(per.values()), "example_papers": papers[:5]})
    return sorted(out, key=lambda x: (-x["papers"], x["name"]))


# ---------------------------------------------------------------------------------------------- ranges

DEC = re.compile(r"(?<![\d.,])(0?\.\d{2,4})(?![\d.])")
RANGE_MEASURES = {k: v[0] for k, v in vocab_patterns.MEASURES.items()
                  if k in ("nDCG", "MAP", "MRR", "Precision", "Recall", "F1", "Accuracy", "ROUGE-1", "ROUGE-2",
                           "ROUGE-L", "BLEU", "METEOR", "BERTScore", "Kendall's tau", "Cohen's kappa",
                           "Krippendorff's alpha", "Fleiss' kappa", "Spearman's rho", "Pearson's r")}


def measures_in(text: str) -> set[str]:
    found = {f"{m.group(1).replace('NDCG', 'nDCG').replace('ndcg', 'nDCG')}@{m.group(2)}"
             for m in re.finditer(vocab_patterns.MEASURE_AT, text)}
    found = {re.sub(r"^(P|Precision)@", "P@", re.sub(r"^(R|Recall)@", "Recall@", f)) for f in found}
    for name, rx in RANGE_MEASURES.items():
        if re.search(rx, text):
            found.add(name)
    if any(f.startswith("nDCG@") for f in found):
        found.discard("nDCG")
    if any(f.startswith("Recall@") for f in found):
        found.discard("Recall")
    if any(f.startswith("P@") for f in found):
        found.discard("Precision")
    return found


def datasets_in(text: str) -> set[str]:
    return {name for name, (rx, _) in vocab_patterns.DATASETS.items() if re.search(rx, text)}


def range_evidence(pid: str, lines: list[tuple[int, str]], parsed: dict[str, Any], start: int, end: int
                   ) -> list[dict[str, Any]]:
    """Value evidence: (a) a body sentence naming exactly one dataset and one measure with 0.xx numbers;
    (b) a table caption naming exactly one dataset and one measure, numbers from the 40 lines after it."""
    out = []
    # (a) sentences, with the page of their first line
    buf, page0 = "", None
    sents: list[tuple[str, int]] = []
    for page, text in lines[start:end]:
        if page0 is None:
            page0 = page
        buf = (buf[:-1] if buf.endswith("-") else buf + " ") + text.strip()
        while True:
            m = re.search(r"(?<=[a-z0-9)\]])\.\s+(?=[A-Z])", buf)
            if not m:
                break
            sents.append((buf[: m.start() + 1].strip(), page0))
            buf, page0 = buf[m.end():], page
    for s, page in sents:
        ds, ms = datasets_in(s), measures_in(s)
        vals = [float(m.group(1)) for m in DEC.finditer(s)
                if not re.search(r"(?:\bp|α|alpha)\s*[<=>≤]\s*$", s[max(0, m.start() - 8):m.start()])]
        if len(ds) == 1 and len(ms) == 1 and vals and len(vals) <= 4:
            for v in vals:
                out.append({"dataset": next(iter(ds)), "measure": next(iter(ms)), "paper": pid, "value": v,
                            "page": page + 1, "via": "sentence", "text": s[:160]})
    # (b) table captions
    for c in parsed["captions"]:
        if c["kind"] != "table" or not c["in_body"] or caption_class(c["text"]) not in ("M1", "M3", "C5", "M2"):
            continue
        ds, ms = datasets_in(c["text"]), measures_in(c["text"])
        head = " ".join(t for _, t in lines[c["line"] + 1:c["line"] + 7])     # column header lines
        if not ds:
            ds = datasets_in(head)
        if not ms:
            ms = measures_in(head)
        if len(ds) == 1 and len(ms) == 1:
            body = " ".join(t for _, t in lines[c["line"] + 1:c["line"] + 41] if not wx.CAPTION.match(t))
            vals = [float(v) for v in DEC.findall(body)]
            for v in vals[:60]:
                out.append({"dataset": next(iter(ds)), "measure": next(iter(ms)), "paper": pid, "value": v,
                            "page": c["page"] + 1, "via": f"table {c['number']}", "text": c["text"][:160]})
    return out


def ranges(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for e in evidence:
        if 0.05 <= e["value"] <= 1:      # smaller values are mostly p-values or differences, not scores
            groups[(e["dataset"], e["measure"])].append(e)
    rows = []
    for (d, m), es in sorted(groups.items()):
        vals = [e["value"] for e in es]
        papers = {e["paper"] for e in es}
        sentence_papers = {e["paper"] for e in es if e["via"] == "sentence"}
        lo, hi = (pct(vals, 5), pct(vals, 95)) if len(vals) >= 10 else (min(vals), max(vals))
        why = []
        if len(papers) < 2:
            why.append("one paper only")
        if len(vals) < 3:
            why.append("fewer than 3 values")
        if not sentence_papers:
            why.append("table numbers only (columns may mix measures or datasets)")
        if hi - lo > 0.4:
            why.append("wide spread")
        rows.append({"format": "range-1", "dataset": d, "measure": m, "low": round(lo, 4), "high": round(hi, 4),
                     "n": len(vals), "papers": len(papers),
                     "confidence": "low" if why else "medium", "why_low": why,
                     "sources": [{"paper": e["paper"], "value": e["value"], "page": e["page"], "via": e["via"]}
                                 for e in sorted(es, key=lambda x: (x["paper"], x["page"], x["value"]))][:40],
                     "checked": False})
    return sorted(rows, key=lambda r: (r["confidence"] != "medium", -r["papers"], -r["n"], r["dataset"]))


# ---------------------------------------------------------------------------------------------- main build

def build(corpus: Path, cache: Path, out: Path = HERE) -> dict[str, Any]:
    failed = wx.cache_pdfs(corpus / "pdfs", cache)
    manifest = {m["id"]: m for m in map(json.loads, (corpus / "manifest.jsonl").read_text(encoding="utf-8")
                                        .splitlines()) if m}
    texts = wx.load_cached(cache)
    cards, report, evidence, refs_all = [], {}, [], []
    body_texts: dict[str, str] = {}
    captions_by_class: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for pid in sorted(manifest):
        meta = manifest[pid]
        if pid not in texts:
            report[pid] = {"parsed": False, "problems": [f"no text: {failed.get(pid, 'pdf missing')}"]}
            continue
        pages = texts[pid]
        lines = wx.lines_of(pages)
        parsed = wx.parse(pages)
        heads = wx.headings(lines)
        start = heads[0]["line"] if heads else 0
        end = next((h["line"] for h in heads if h.get("end")), len(lines))
        body_texts[pid] = "\n".join(t for _, t in lines[start:end])
        ptype, why_type = paper_type(meta, parsed, abstract_of(lines, start))
        kinds = section_kinds(parsed["sections"], ptype)
        total = sum(s["words"] for s in parsed["sections"]) or 1
        numbered = any(h["number"] for h in heads)
        card = {"format": "form-1", "id": pid, "type": ptype,
                "sections": [{"title": s["title"], "kind": k, "share": round(s["words"] / total, 3)}
                             for s, k in zip(parsed["sections"], kinds)],
                "pages": meta.get("pages"), "tables": parsed["tables"], "equations": parsed["equations"],
                "algorithm": parsed["algorithm"], "checked": False}
        problems = []
        if len(parsed["sections"]) < 4:
            problems.append(f"only {len(parsed['sections'])} sections found")
        if not numbered:
            problems.append("no numbered headings (unnumbered reader used)")
        if not parsed["has_reference_list"]:
            problems.append("no reference-list heading found")
        elif len(parsed["references"]) < 10:
            problems.append(f"only {len(parsed['references'])} references parsed")
        if "intro" not in kinds:
            problems.append("no introduction section found")
        if "conclusion" not in kinds:
            problems.append("no conclusion section found")
        for s, k in zip(parsed["sections"], kinds):
            if s["words"] < 40 and k not in ("other", "limitations"):
                problems.append(f"section '{s['title'][:40]}' has only {s['words']} words")
        cards.append(card)
        report[pid] = {"parsed": True, "type": ptype, "type_reason": why_type, "topic_group": meta.get("topic_group"),
                       "sections": len(parsed["sections"]), "subsections": len(parsed["subheadings"]),
                       "numbered": numbered, "words": parsed["words"], "tables": parsed["tables"],
                       "figures": parsed["figures"], "equations": parsed["equations"],
                       "algorithm": parsed["algorithm"], "references": len(parsed["references"]),
                       "pages": meta.get("pages"), "problems": problems}
        for c in parsed["captions"]:
            if c["kind"] == "table" and c["in_body"]:
                k = caption_class(c["text"])
                c2 = {"source": pid, "page": c["page"] + 1, "caption": first_sentence(c["text"]), "type": ptype}
                captions_by_class[k or "unclassified"].append(c2)
        evidence += range_evidence(pid, lines, parsed, start, end)
        for r in parsed["references"]:
            refs_all.append(r | {"source_paper": pid})

    # forms.jsonl
    (out / "forms.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cards), encoding="utf-8")

    # donors.json
    donors = choose_donors(cards, report)
    (out / "donors.json").write_text(json.dumps(donors, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # catalogue.json
    cat: dict[str, Any] = {"format": "catalogue-1",
                           "method": "Each real table caption (before the references) is sorted by the first "
                                     "matching rule in order " + " ".join(catalogue_spec.ORDER) + "; count = "
                                     "captions sorted into the entry; examples prefer papers of the entry's type."}
    for key in sorted(catalogue_spec.SPEC):
        spec = catalogue_spec.SPEC[key]
        caps = captions_by_class.get(key, [])
        same = [c for c in caps if c["type"] == spec["type"]] + [c for c in caps if c["type"] != spec["type"]]
        seen, examples = set(), []
        for c in same:
            if c["source"] in seen:
                continue
            seen.add(c["source"])
            examples.append({"source": c["source"], "page": c["page"], "caption": c["caption"]})
            if len(examples) >= 8:
                break
        cat[key] = {"name": spec["name"], "type": spec["type"], "columns_pattern": spec["columns_pattern"],
                    "row_kinds": spec["row_kinds"], "notes_pattern": spec["notes_pattern"],
                    "caption_patterns": examples, "facts_needed": spec["facts_needed"],
                    "count": len(caps), "papers": len({c["source"] for c in caps})}
    cat["unclassified"] = {"count": len(captions_by_class.get("unclassified", [])),
                           "examples": [{"source": c["source"], "page": c["page"], "caption": c["caption"]}
                                        for c in captions_by_class.get("unclassified", [])[:10]]}
    (out / "catalogue.json").write_text(json.dumps(cat, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # vocab.json
    at = Counter()
    at_papers: dict[str, set[str]] = defaultdict(set)
    for pid, t in body_texts.items():
        for m in measures_in_at(t):
            at[m] += 1
            at_papers[m].add(pid)
    measures = count_names(vocab_patterns.MEASURES, body_texts) + [
        {"name": m, "aliases": [m], "kind": "cutoff measure", "papers": len(at_papers[m]), "mentions": at[m],
         "example_papers": sorted(at_papers[m])[:5]} for m in at]
    measures.sort(key=lambda x: (-x["papers"], x["name"]))
    webis = Counter()
    webis_papers: dict[str, set[str]] = defaultdict(set)
    for pid, t in body_texts.items():
        for m in re.findall(r"\bWebis-[A-Za-z]+(?:-[A-Za-z]+)*-\d{2}\b", t):
            webis[m] += 1
            webis_papers[m].add(pid)
    datasets = count_names(vocab_patterns.DATASETS, body_texts) + [
        {"name": n, "aliases": [n], "kind": "Webis corpus", "papers": len(webis_papers[n]), "mentions": webis[n],
         "example_papers": sorted(webis_papers[n])[:5]} for n in webis]
    datasets.sort(key=lambda x: (-x["papers"], x["name"]))
    vocab = {"format": "vocab-1",
             "method": "Regex counts in body text only (first heading to the reference list). papers = papers "
                       "naming it at least once; mentions = all matches. Patterns: packs/webis/vocab_patterns.py.",
             "datasets": datasets, "measures": measures,
             "baselines": count_names(vocab_patterns.BASELINES, body_texts),
             "encoders": count_names(vocab_patterns.ENCODERS, body_texts),
             "tests": count_names(vocab_patterns.TESTS, body_texts)}
    (out / "vocab.json").write_text(json.dumps(vocab, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # ranges.jsonl
    rows = ranges(evidence)
    (out / "ranges.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    # references.jsonl
    pool = dedupe_references(refs_all)
    (out / "references.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in pool),
                                          encoding="utf-8")

    # lengths.json
    lengths = length_stats(cards, report)
    (out / "lengths.json").write_text(json.dumps(lengths, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    rep = {"format": "extract-report-1", "papers": len(manifest), "parsed": sum(1 for r in report.values()
                                                                                  if r["parsed"]),
           "failed": {p: r["problems"] for p, r in report.items() if not r["parsed"]}, "per_paper": report}
    (out / "extract-report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"papers": len(manifest), "parsed": rep["parsed"], "form_cards": len(cards),
            "types": dict(Counter(c["type"] for c in cards)),
            "donors": {k: len(donors[k]) for k in ("method", "collection")},
            "catalogue": {k: cat[k]["count"] for k in sorted(catalogue_spec.SPEC)} | {
                "unclassified": cat["unclassified"]["count"]},
            "vocab": {k: len(vocab[k]) for k in ("datasets", "measures", "baselines", "encoders", "tests")},
            "ranges": len(rows), "ranges_medium": sum(1 for r in rows if r["confidence"] == "medium"),
            "references_raw": len(refs_all), "references": len(pool),
            "papers_with_problems": sum(1 for r in report.values() if r.get("problems"))}


def measures_in_at(text: str) -> list[str]:
    out = []
    for m in re.finditer(vocab_patterns.MEASURE_AT, text):
        name = m.group(1)
        name = {"NDCG": "nDCG", "ndcg": "nDCG", "Precision": "P", "R": "Recall", "Hit": "Hits",
                "Judged": "judged"}.get(name, name)
        out.append(f"{name}@{m.group(2)}")
    return out


def choose_donors(cards: list[dict[str, Any]], report: dict[str, Any], n: int = 25) -> dict[str, Any]:
    """Score every parsed paper as a donor for each type; the top n per type, each with its reason. A paper of
    the other type is never a donor; 'other' papers fill up a type only when it has fewer than n papers."""
    def score(c: dict[str, Any], want: str) -> tuple[int, list[str]]:
        r = report[c["id"]]
        kinds = [s["kind"] for s in c["sections"]]
        pts, why = 0, []
        if c["type"] == want:
            pts += 4
            why.append(f"typed {want} ({r['type_reason']})")
        else:
            why.append(f"typed {c['type']}, filler ({r['type_reason']})")
        if r["topic_group"] in (1, 2):
            pts += 2
            why.append(f"topic group {r['topic_group']} (IR/RAG)")
        if 5 <= len(c["sections"]) <= 8:
            pts += 1
            why.append(f"{len(c['sections'])} sections")
        if "related" in kinds:
            pts += 1
            why.append("has related work")
        need = ("setup", "results") if want == "method" else ("collection",)
        if any(k in kinds for k in need):
            pts += 1
            why.append("has " + "/".join(k for k in need if k in kinds) + " section")
        if r["tables"] >= 2:
            pts += 1
            why.append(f"{r['tables']} tables")
        if r["numbered"] and not r["problems"]:
            pts += 2
            why.append("clean parse")
        elif r["problems"]:
            pts -= len(r["problems"])
            why.append("parse problems: " + "; ".join(r["problems"]))
        if r["pages"] and r["pages"] <= 12:
            pts += 1
            why.append(f"{r['pages']} pages")
        return pts, why

    out: dict[str, Any] = {"format": "donors-1",
                           "rule": "Code score per paper: +4 typed as this type, +2 topic group 1-2, +1 5-8 "
                                     "sections, +1 related work, +1 setup/results (method) or collection section "
                                     "(collection), +1 two or more tables, +2 clean parse (minus one per parse "
                                     "problem), +1 at most 12 pages. Top 25 per type; Aditya confirms.",
                           "method": [], "collection": [], "reasons": {}, "scores": {}}
    for want in ("method", "collection"):
        pool = [c for c in cards if c["type"] in (want, "other")]
        ranked = sorted(pool, key=lambda c: (-score(c, want)[0], c["id"]))
        typed = [c for c in ranked if c["type"] == want]
        filler = [c for c in ranked if c["type"] != want]
        chosen = (typed + filler)[:n] if len(typed) < n else typed[:n]
        for c in chosen:
            pts, why = score(c, want)
            out[want].append(c["id"])
            out["reasons"].setdefault(c["id"], {})[want] = "; ".join(why)
            out["scores"].setdefault(c["id"], {})[want] = pts
        out[f"{want}_typed_available"] = len(typed)
    return out


def dedupe_references(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per normalized title (first 12 title words); keeps the most complete record; ids R0001...
    Entries whose title looks broken (starts lowercase, holds 'In Proceedings', under 3 words) are dropped."""
    best: dict[str, dict[str, Any]] = {}
    count: Counter = Counter()
    for r in refs:
        title = r["title"]
        if not title[:1].isupper() and not title[:1].isdigit():
            continue
        if re.search(r"In Proceedings|In:|, in:|et al\.", title) or len(title.split()) < 3:
            continue
        if not (1950 <= r["year"] <= 2026):
            continue
        key = " ".join(wx.norm_title(title).split()[:12])
        count[key] += 1
        cur = best.get(key)
        score = len(r["authors"]) + (5 if r.get("venue") else 0)
        if cur is None or score > cur["_s"]:
            best[key] = {"authors": r["authors"], "year": r["year"], "title": title, "venue": r.get("venue"),
                         "source_paper": r["source_paper"], "_s": score}
    out = []
    for i, (key, r) in enumerate(sorted(best.items(), key=lambda kv: (kv[1]["year"], kv[0])), 1):
        r.pop("_s")
        out.append({"id": f"REF{i:04d}"} | r | {"cited_by": count[key]})
    return out


def length_stats(cards: list[dict[str, Any]], report: dict[str, Any]) -> dict[str, Any]:
    good = [c for c in cards if not any("sections found" in p or "numbered" in p for p in report[c["id"]]["problems"])]
    shares: dict[str, dict[str, Any]] = {}
    for t in ("all", "method", "collection", "other"):
        sel = [c for c in good if t == "all" or c["type"] == t]
        per_kind: dict[str, Any] = {}
        for k in KINDS:
            vals = [sum(s["share"] for s in c["sections"] if s["kind"] == k) for c in sel]
            present = [v for v in vals if v > 0]
            if present:
                per_kind[k] = summary(present) | {"present_in": round(len(present) / len(sel), 3)}
        shares[t] = {"papers": len(sel), "kinds": per_kind}
    counts_keys = ("words", "tables", "figures", "equations", "references", "pages", "sections")
    per_paper = {c["id"]: {k: report[c["id"]][k] for k in counts_keys} for c in cards}
    realism = {}
    for t in ("all", "method", "collection", "other"):
        sel = [c["id"] for c in cards if t == "all" or c["type"] == t]
        realism[t] = {k: summary([float(per_paper[p][k]) for p in sel if per_paper[p][k] is not None], 1)
                      for k in counts_keys}
    return {"format": "lengths-1",
            "method": "share = words of a top-level section (with its subsections) / words of all top-level "
                      "sections, pypdf text (paperfactory.webis_extract). Shares of several sections of one kind "
                      "are summed per paper; stats over papers that have the kind (present_in = share of papers). "
                      "Papers with fewer than 4 sections or without numbered headings are left out of the shares. "
                      "Realism counts: words = body (first heading to references), tables/figures = distinct "
                      "caption numbers before the references, equations = numbered display equations, references "
                      "= parsed reference entries, pages = PDF pages (manifest).",
            "shares": shares, "realism": realism, "per_paper": per_paper}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__)
        return 2
    print(json.dumps(build(Path(args[0]), Path(args[1])), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
