"""Questions and gold for kgbench (CONTRACT section 6). Haiku proposes; Python checks ids, evidence and set logic.

Question-first: candidate questions are written from the published papers (the world's statements are hints, never
evidence); gold names passages, Python builds quotes and offsets and derives min_papers and papers_options.
"""
from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor

from . import papers as P
from .llm import Config, StageError, ask_items, ask_json, sha

CATEGORIES = ["explanation", "synthesis", "claim_verification", "citation_fidelity", "methodology", "conceptual",
              "scope_limitations", "contradiction_uncertainty", "implication", "factual"]
VERDICTS = ("supported", "contradicted", "insufficient_support")
FIDELITY_VERDICT = {"accurate": "supported", "overstated": "insufficient_support", "inaccurate": "contradicted"}
VERDICT_CATEGORIES = ("claim_verification", "citation_fidelity")
JACCARD_MAX = 0.6
QF_MODE = "question_first"
QF_GOLD_BATCH = 6
QF_EFFORT = "low"      # question and gold calls: at the default effort ~80% of the output tokens were hidden reasoning
QF_GOLD_EFFORT = "medium"  # gold at low effort had thinner qualifications (1.21 vs 1.58 per question)
FACTUAL_SHARE = 0.2          # at most this share of released questions may be plain factual lookups
MAX_TARGET_USES = 2          # a candidate is dropped when every point it targets already has this many candidates


# ---------------------------------------------------------------- small helpers

def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"[\"\u201c][^\"\u201d]*[\"\u201d]", " ", text).lower())     # quoted titles do not count


def jaccard(a: str, b: str) -> float:
    x, y = set(tokens(a)), set(tokens(b))
    return len(x & y) / len(x | y) if x | y else 0.0


def papers_block(papers: dict[str, str]) -> str:
    return "\n\n".join(f"=== {k} ===\n{v}" for k, v in papers.items())


def batches(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def ev_index(ledger: dict) -> dict[str, dict]:
    return {e["id"]: e for e in ledger["evidence"]}


def _strs(x) -> bool:
    return isinstance(x, list) and all(isinstance(i, str) for i in x)


def paragraph_of(text: str, start: int, end: int) -> str:
    """The whole paragraph (blank-line separated) around [start, end)."""
    a = text.rfind("\n\n", 0, start)
    b = text.find("\n\n", end)
    return text[a + 2 if a >= 0 else 0: b if b >= 0 else len(text)].strip()


def passage(e: dict, papers: dict[str, str]) -> dict:
    return {"id": e["id"], "paper": e["paper_id"], "section": e.get("section", ""), "quote": e["quote"],
            "paragraph": paragraph_of(papers.get(e["paper_id"], ""), e["start"], e["end"])}


# ---------------------------------------------------------------- private ids

def private_ids(study: dict | None, ledger: dict) -> set[str]:
    """The actual ids of this study and ledger: paper, entity, design, proposition, measurement, derived, evidence.
    Short purely alphabetic ids (like "A") are left out because they equal ordinary words."""
    ids = set(ledger.get("documents", {})) | {e["id"] for e in ledger["evidence"]}
    for s in (study or {}).get("papers", []):
        ids.add(s["id"])
    for table in ("entities", "designs", "propositions", "measurements", "derived"):
        ids |= {x["id"] for x in (study or {}).get(table, [])}
    return {i for i in ids if i and not (i.isalpha() and len(i) < 3)}


def private_id_hits(text: str, ids: set[str]) -> list[str]:
    """Ids found in text: case-sensitive, at word boundaries."""
    return sorted(i for i in ids if re.search(rf"(?<![A-Za-z0-9_]){re.escape(i)}(?![A-Za-z0-9_])", text))


# ---------------------------------------------------------------- questions

VAGUE_REFERENT = re.compile(
    r"\b(?:the|this|that|these|those|our)\s+(?:(?:first|second|third|later|earlier|former|latter|proposed|present|current|"
    r"new|main|original|cited|citing)\s+)*"
    r"(?:paper|papers|study|studies|article|work|approach|framework|authors|analysis)\b", re.I)
TITLE_MARK = re.compile(r"[\"\u201c\u201d*_]")


def vague_referents(question: str) -> list[str]:
    """Phrases such as "the later paper" or "the proposed approach" that point at a document without identifying it.
    A question that gives a work's title in quotation marks (or italics) is allowed to use them."""
    if TITLE_MARK.search(question):
        return []
    return [m.group(0) for m in VAGUE_REFERENT.finditer(question)]


def _candidate_shape(c) -> list[str]:
    if not (isinstance(c, dict) and isinstance(c.get("category"), str) and isinstance(c.get("question"), str)
            and _strs(c.get("targets"))):
        return ["needs string category, string question, list-of-strings targets"]
    return []


# ---------------------------------------------------------------- gold

def papers_for_sets(props: list[dict], ledger: dict) -> tuple[int, list[list[str]]]:
    """(min_papers, papers_options): over one chosen evidence set per required proposition, the fewest distinct
    papers, and every paper set that reaches it. Exact: reachable paper unions are folded proposition by proposition."""
    ev = ev_index(ledger)
    states = {frozenset()}
    for p in props:
        options = {frozenset(ev[i]["paper_id"] for i in s) for s in p["evidence_sets"]}
        states = {a | b for a in states for b in options}
    low = min(len(s) for s in states)
    return low, sorted(sorted(s) for s in states if len(s) == low)


def paper_unions(props: list[dict], paper_of) -> list[frozenset]:
    """Every paper set an answer path can use: one evidence set (AND) chosen per proposition (OR between sets)."""
    states = {frozenset()}
    for p in props:
        options = {frozenset(paper_of(i) for i in s) for s in p["evidence_sets"]}
        states = {a | b for a in states for b in options}
    return list(states)


def fidelity_problems(props: list[dict], citing: str, cited: str, paper_of) -> list[str]:
    """Citation fidelity compares the citing paper's description with the cited paper's own text, so no answer path
    may rest on the citing paper alone or on the cited paper alone: every path must use passages of both."""
    bad = [u for u in paper_unions(props, paper_of) if not {citing, cited} <= u]
    if not bad:
        return []
    only = sorted({x for u in bad for x in u})
    return [f"citation_fidelity evidence must contain passages of both the citing paper ({citing}) and the cited "
            f"paper ({cited}) in every answer path; a path uses only {only}. Put the citing paper's passage and the "
            "cited paper's passage together in ONE inner evidence set"]


def _words(text: str) -> set[str]:
    return {w for w in tokens(text) if len(w) > 3}


def unsupported_answer_sentences(g: dict, floor: float = 0.3) -> list[str]:
    """Sentences of the reference answer whose content words are mostly absent from every gold item (required
    propositions, essential qualifications, optional context): a statement without an evidence-bearing item.
    Python's cheap guard (a paraphrase keeps most words); the judge reads the passages. Not a per-call check: a
    hit goes to the one focused repair, so it never costs a full-corpus retry."""
    items = [p["meaning"] for p in g["required_propositions"]]
    items += [x["text"] for k in ("essential_qualifications", "optional_context") for x in g.get(k) or []]
    have = set().union(*[_words(t) for t in items]) if items else set()
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", g["reference_answer"].strip()):
        w = _words(sent)
        if w and len(w & have) / len(w) < floor:
            out.append(sent)
    return out


def _numbers(text: str) -> list[tuple[float, int]]:
    """(value, decimals as written) of every number in a text; thousands separators removed."""
    return [(float(t), len(t.split(".")[1]) if "." in t else 0)
            for t in P.NUM.findall(re.sub(r"(?<=\d),(?=\d{3}\b)", "", text))]


def evidence_text(e: dict, papers: dict[str, str]) -> str:
    """What one evidence record states: its quote; for a table row also the table's header line and caption."""
    if not e["quote"].lstrip().startswith("|"):
        return e["quote"]
    doc = papers.get(e["paper_id"], "")
    a = doc.rfind("\n\n", 0, e["start"])
    a = a + 2 if a >= 0 else 0
    before = paragraph_of(doc, max(a - 3, 0), max(a - 2, 0)) if a > 2 else ""
    return "\n".join([before if before.startswith("**Table") else "", doc[a:].split("\n", 1)[0], e["quote"]])


def unsupported_numbers(g: dict, ledger: dict, papers: dict[str, str]) -> list[str]:
    """Numbers that a required proposition or an essential qualification states but an evidence set of that item
    does not contain (as written, rounded, as a percentage, or as the sum or difference of two numbers there).
    Deterministic part of evidence sufficiency; integers up to 10 are not checked (counts and names such as "top 10").
    A hit goes to the one gold repair; whether the passages support the wording stays the judge's call."""
    ev = ev_index(ledger)
    out = []
    items = [(p["id"], p["meaning"], p["evidence_sets"]) for p in g["required_propositions"]]
    items += [(f"essential qualification {n}", x["text"], x["evidence_sets"])
              for n, x in enumerate(g.get("essential_qualifications") or [], 1)]
    for name, text, sets in items:
        want = [(v, d) for v, d in _numbers(text) if not (d == 0 and v <= 10)]
        for ids in sets if want else []:
            have = {v for i in ids if i in ev for v, _ in _numbers(evidence_text(ev[i], papers))}
            pool = have | {h * 100 for h in have} | {h / 100 for h in have}
            if len(have) <= 40:
                pool |= {abs(a - b) for a in have for b in have} | {a + b for a in have for b in have}
            miss = sorted({v for v, d in want if not any(abs(h - v) < 1e-9 or abs(round(h, d) - v) < 1e-9 for h in pool)})
            if miss:
                out.append(f"{name} states {', '.join(f'{v:g}' for v in miss)} but its evidence {ids} does not")
    return out


def gold_problems(g: dict, q: dict, ledger: dict) -> list[str]:
    """Integrity checks of one gold entry (Haiku's part) against the ledger and its question."""
    ev = ev_index(ledger)
    f = []
    if not isinstance(g.get("reference_answer"), str) or not g["reference_answer"].strip():
        f.append("reference_answer must be a non-empty string")
    for k in ("qualifications", "unjustified_conclusions"):
        if not _strs(g.get(k)):
            f.append(f"{k} must be a list of strings (not a bare string)")
    if q["category"] == "claim_verification" and g.get("verdict") not in VERDICTS:
        f.append("verdict must be supported, contradicted or insufficient_support for claim_verification")
    for k in ("essential_qualifications", "optional_context"):
        for n, it in enumerate(g.get(k) or []):
            sets = it.get("evidence_sets") if isinstance(it, dict) else None
            if not (isinstance(it, dict) and isinstance(it.get("text"), str) and isinstance(sets, list) and sets
                    and all(_strs(x) and x for x in sets)):
                f.append(f"{k}[{n}] needs a text and non-empty evidence_sets")
            elif unknown := sorted({i for x in sets for i in x if i not in ev}):
                f.append(f"{k}[{n}]: evidence ids {unknown} do not exist")
    props = g.get("required_propositions")
    if not isinstance(props, list) or not props:
        return f + ["required_propositions must be a non-empty list"]
    if g.get("citing_paper") and g.get("cited_paper"):
        f += fidelity_problems(props, g["citing_paper"], g["cited_paper"], lambda i: ev[i]["paper_id"] if i in ev else "")
    seen = set()
    for n, p in enumerate(props):
        name = p.get("id") if isinstance(p, dict) else n
        sets = p.get("evidence_sets") if isinstance(p, dict) else None
        if not (isinstance(p, dict) and isinstance(p.get("id"), str) and isinstance(p.get("meaning"), str) and p["meaning"].strip()):
            f.append(f"required_propositions[{n}] needs string id and meaning")
            continue
        if p["id"] in seen:
            f.append(f"duplicate proposition id {p['id']}")
        seen.add(p["id"])
        if not isinstance(sets, list) or not sets or not all(_strs(s) and s for s in sets):
            f.append(f"{name}: evidence_sets must be a non-empty list of non-empty id lists")
            continue
        for i in sorted({i for s in sets for i in s}):
            if i not in ev:
                f.append(f"{name}: evidence id {i} does not exist")
    return f


# ---------------------------------------------------------------- selection

def select(questions: list[dict], gold: list[dict], n: int) -> tuple[list[dict], list[dict]]:
    """At most n questions with status "kept" and gold. Non-guessable first, then gold the judge found minimal, then
    questions whose target points no picked question has yet (so one result is not asked again and again), then
    spread over category and target papers (greedy); plain factual lookups are capped at FACTUAL_SHARE of n. Fewer
    than n is fine. Returned in input order."""
    g = {x["question_id"]: x for x in gold}
    pool = [q for q in questions if q.get("status") == "kept" and q["id"] in g]
    cats: dict[str, int] = {}
    used: set[str] = set()
    asked: set[str] = set()
    picked = []

    def repeats(q) -> int:
        """0 = some target point is new (or no targets recorded), 1 = every target point was already asked."""
        t = set(q.get("targets") or [])
        return int(bool(t) and t <= asked)

    def papers_of(q):
        return set(g[q["id"]]["papers_options"][0]) if g[q["id"]]["papers_options"] else set()

    cap = max(1, int(FACTUAL_SHARE * n))
    while pool and len(picked) < n:
        if cats.get("factual", 0) >= cap:
            pool = [q for q in pool if q["category"] != "factual"]
            if not pool:
                break
        q = min(pool, key=lambda q: ("guessable" in q.get("flags", []), "gold_not_minimal" in q.get("flags", []),
                                     repeats(q), cats.get(q["category"], 0), -len(papers_of(q) - used), q["id"]))
        pool.remove(q)
        picked.append(q)
        cats[q["category"]] = cats.get(q["category"], 0) + 1
        used |= papers_of(q)
        asked |= set(q.get("targets") or [])
    picked.sort(key=lambda q: questions.index(q))
    return picked, [g[q["id"]] for q in picked]


# ---------------------------------------------------------------- question-first path (CONTRACT 6b)
# Study -> approved papers -> candidate questions -> gold with passage ids -> blind validation. The ledger holds
# only the evidence that gold entries cite; Python builds each evidence record from a (paper, passage id) pair.

def study_points(study: dict) -> list[dict]:
    """What each paper was planned to say, as hints for question writing (never as evidence)."""
    out = []
    for p in study["propositions"]:
        item = {"id": f"{p['paper']}:{p['id']}", "paper": p["paper"], "kind": p["type"],
                "role": "attribution" if p["type"] == "AttributedClaim" else "original", "planned": p["statement"]}
        if item["role"] == "attribution":
            item["cites_paper"] = p.get("attributes_to")
        out.append(item)
    return out


def qf_question_problems(c: dict, points: dict[str, dict], ids: set[str]) -> list[str]:
    f = []
    if c["category"] not in CATEGORIES:
        f.append(f"unknown category {c['category']!r}")
    if not c["question"].strip():
        f.append("empty question")
    bad = [t for t in c["targets"] if t not in points]
    if bad or not c["targets"]:
        f.append(f"targets missing or unknown: {bad}")
    if hits := private_id_hits(c["question"], ids):
        f.append(f"question contains private ids {hits}")
    if c["category"] == "citation_fidelity" and sum(points.get(t, {}).get("role") == "attribution"
                                                    for t in c["targets"]) != 1:
        f.append("citation_fidelity needs exactly one attribution target")
    return f


def generate_questions_qf(papers: dict[str, str], study: dict, options: dict | None, cfg: Config) -> list[dict]:
    """Candidates [{id, category, question, targets}] from the published papers plus the study's planned points;
    no ledger needed. One Haiku call; invalid candidates are dropped individually with reasons in cfg.log."""
    pts = study_points(study)
    by = {x["id"]: x for x in pts}
    links = [{k: x[k] for k in ("from", "to", "kind")} for x in study.get("links", [])]
    good, bad = ask_items(cfg, "questions", "questions_from_papers", "candidates", _candidate_shape, effort=QF_EFFORT,
                          envelope=lambda o: [] if o["candidates"] else ["write at least one candidate"],
                          papers=papers_block(papers), points=pts, links=links,
                          opportunities=[], options=options or {},
                          n=str(cfg.n_candidates))
    ids = private_ids(study, {"evidence": [], "occurrences": [], "documents": papers})
    ids |= {x["id"] for x in pts}
    kept, rejected = [], [{"item": b["item"], "why": b["fails"]} for b in bad]
    uses: dict[str, int] = {}
    for c in good:
        c = {"category": c["category"], "question": c["question"].strip(), "targets": list(dict.fromkeys(c["targets"]))}
        why = qf_question_problems(c, by, ids)
        if not why and any(jaccard(c["question"], k["question"]) > JACCARD_MAX for k in kept):
            why = ["near duplicate of an earlier candidate"]
        if not why and all(uses.get(t, 0) >= MAX_TARGET_USES for t in c["targets"]):
            why = [f"every point it targets already has {MAX_TARGET_USES} candidates: the same result asked again"]
        if not why:
            for t in c["targets"]:
                uses[t] = uses.get(t, 0) + 1
        if not why and (hits := vague_referents(c["question"])):
            c["source_referents"] = hits          # not rejected: the gold call rewrites it (question_review)
        (rejected.append({**c, "why": why}) if why else kept.append(c))
    out = [{"id": f"Q{n:02d}", **c} for n, c in enumerate(kept, 1)]
    cfg.record({"stage": "questions.filter", "ok": True, "kept": len(out), "rejected": rejected})
    return out


def numbered_papers(papers: dict[str, str]) -> str:
    return "\n\n".join(f"=== {k} ===\n{P.numbered(v)}" for k, v in papers.items())


def _ref_sets_problems(name: str, sets, spans: dict) -> list[str]:
    if not isinstance(sets, list) or not sets or not all(_strs(x) and x for x in sets):
        return [f"{name}: evidence_sets must be a non-empty list of non-empty lists of passage ids"]
    f = []
    for ref in sorted({r for x in sets for r in x}):
        pid, _, pas = ref.partition(":")
        if pid not in spans:
            f.append(f"{name}: {ref!r} must look like PaperX:P012 with a known paper label")
        elif pas not in spans[pid]:
            f.append(f"{name}: passage {ref!r} does not exist")
    return f


def _qf_gold_item(by_q: dict, spans: dict, points: dict | None = None, review: bool = True):
    """Per-item check of one gold entry with passage refs ("PaperX:P012"). Evidence sets: inner list = AND, outer = OR."""
    def check(g) -> list[str]:
        q = by_q.get(g.get("question_id"))
        if q is None:
            return [f"unknown question_id {g.get('question_id')!r}"]
        if not isinstance(g.get("answerable"), bool):
            return ["answerable must be true or false"]
        if not isinstance(g.get("reference_answer"), str) or not g["reference_answer"].strip():
            return ["reference_answer must be a non-empty string"]
        if not g["answerable"]:
            return []
        f = [f"{k} must be a list of strings" for k in ("unjustified_conclusions",) if not _strs(g.get(k))]
        f += _review_problems(g, q) if review else []
        if q["category"] in VERDICT_CATEGORIES and g.get("verdict") not in VERDICTS:
            f.append(f"verdict must be one of {list(VERDICTS)} for {q['category']}")
        for k in ("essential_qualifications", "optional_context"):
            items = g.get(k)
            if not isinstance(items, list):
                f.append(f"{k} must be a list (empty if none)")
                continue
            for n, it in enumerate(items):
                if not (isinstance(it, dict) and isinstance(it.get("text"), str) and it["text"].strip()):
                    f.append(f"{k}[{n}] needs a text")
                else:
                    f += _ref_sets_problems(f"{k}[{n}]", it.get("evidence_sets"), spans)
        props = g.get("required_propositions")
        if not isinstance(props, list) or not props:
            return f + ["required_propositions must be a non-empty list when answerable"]
        seen = set()
        for n, pr in enumerate(props):
            if not (isinstance(pr, dict) and isinstance(pr.get("id"), str) and isinstance(pr.get("meaning"), str)
                    and pr["meaning"].strip()):
                f.append(f"required_propositions[{n}] needs string id and meaning")
                continue
            if pr["id"] in seen:
                f.append(f"duplicate proposition id {pr['id']}")
            seen.add(pr["id"])
            f += _ref_sets_problems(pr["id"], pr.get("evidence_sets"), spans)
        if f:
            return f
        if q["category"] == "citation_fidelity" and points:
            att = next((points[t] for t in q["targets"] if points.get(t, {}).get("role") == "attribution"), None)
            if att and att.get("cites_paper"):
                f += fidelity_problems(props, att["paper"], att["cites_paper"], lambda r: r.partition(":")[0])
        return f
    return check


def _fidelity_papers(q: dict, points: dict) -> dict:
    """{"citing_paper", "cited_paper"} of a citation_fidelity question (from the one attribution target), else {}."""
    if q["category"] != "citation_fidelity":
        return {}
    att = next((points[t] for t in q["targets"] if points.get(t, {}).get("role") == "attribution"), None)
    return {"citing_paper": att["paper"], "cited_paper": att.get("cites_paper")} if att else {}


REVIEW_CHECKS = ("standalone", "referent_clear", "corpus_specific", "no_source_hints", "scoped", "natural",
                 "no_leak", "gold_fits")


def _review_problems(g: dict, q: dict) -> list[str]:
    """question_review of one gold entry: eight booleans, issues, and a revised question exactly when one is needed."""
    r = g.get("question_review")
    if not isinstance(r, dict) or not all(isinstance(r.get(k), bool) for k in REVIEW_CHECKS):
        return [f"question_review needs the booleans {list(REVIEW_CHECKS)}"]
    if not _strs(r.get("issues")):
        return ["question_review.issues must be a list of strings"]
    rev = r.get("revised_question")
    need = bool(q.get("source_referents")) or not all(r[k] for k in REVIEW_CHECKS)
    if need and not (isinstance(rev, str) and rev.strip()):
        return ["revised_question is required because the question points at a document or failed a check"]
    if not need and rev is not None:
        return ["revised_question must be null when every check is true and no source referent was found"]
    if isinstance(rev, str):
        if hits := vague_referents(rev):
            return [f"revised_question still points at a document without a quoted title: {hits}"]
        if re.search(r"\bPaper[A-Z]\b|\bP\d{3}\b|\bK\d{2}\b", rev):
            return ["revised_question contains a paper label or passage id"]
    return []


def _qf_gold_batch(batch: list[dict], papers: dict, block: str, spans: dict, points: dict, cfg: Config,
                   dropped: list) -> list[dict]:
    by_q = {q["id"]: q for q in batch}
    qs = [{"question_id": q["id"], "category": q["category"], "question": q["question"],
           "source_referents": q.get("source_referents", []), **_fidelity_papers(q, points),
           "points": [{"paper": points[t]["paper"], "planned": points[t]["planned"]} for t in q["targets"]
                      if t in points]} for q in batch]
    good, bad = ask_items(cfg, f"gold:{batch[0]['id']}", "gold_from_passages", "gold",
                          _qf_gold_item(by_q, spans, points), effort=QF_GOLD_EFFORT,
                          ident=lambda g: g.get("question_id"), expected=list(by_q), papers=block, questions=qs)
    for b in bad:
        dropped.append({"question": b["id"], "why": b["fails"]})
    out = []
    for g in good:
        if not g["answerable"]:
            dropped.append({"question": g["question_id"], "why": ["unanswerable: " + g["reference_answer"]]})
        else:
            out.append(g)
    return out


def apply_revisions(candidates: list[dict], reviews: dict[str, dict]) -> list[dict]:
    """Candidates whose gold came with a revised question get that wording (the original is kept as
    `original_question`); the gold was written for the revised wording. `reviews` = the gold stage's "revisions"."""
    rev = {k: v for k, v in reviews.items() if v.get("revised_question")}
    return [{**q, "original_question": q["question"], "question": rev[q["id"]]["revised_question"].strip(),
             "question_issues": rev[q["id"]]["issues"]} if q["id"] in rev else q for q in candidates]


LEAK_TRIGRAMS = 4        # new word trigrams a rewrite copies from the gold text before it counts as a leak


def _trigrams(text: str) -> set:
    w = [x[:5] for x in re.findall(r"[a-z]+", text.lower())]
    return {tuple(w[i:i + 3]) for i in range(len(w) - 2)}


def _gold_text(g: dict) -> str:
    items = list(g.get("required_propositions") or []) + list(g.get("essential_qualifications") or [])
    return " ".join([g.get("reference_answer") or ""] + [x.get("meaning") or x.get("text") or "" for x in items])


def rewrite_leak(original: str, revised: str, golds: list[dict]) -> list[str]:
    """Cheap leak check of a rewrite: word trigrams that the revised wording adds to the original and that also stand
    in the gold text (reference answer, required propositions, qualifications) of any of `golds`. Returns them when
    there are at least LEAK_TRIGRAMS (the rewrite states what the answer should supply), else []."""
    new = _trigrams(revised) - _trigrams(original)
    hits = sorted(" ".join(x) for x in new & set().union(*[_trigrams(_gold_text(g)) for g in golds]))
    return hits if len(hits) >= LEAK_TRIGRAMS else []


QUESTION_LEAK_TRIGRAMS = 6   # trigrams of ANY question copied from its gold text or cited passages


def question_leak(question: str, golds: list[dict], spans: dict) -> list[str]:
    """Cheap leak check of a question as it stands: its word trigrams (outside quoted titles) that also stand in the
    gold text or in the passages the gold cites. At least QUESTION_LEAK_TRIGRAMS of them -> the hits, else []."""
    cited = [spans[r.partition(":")[0]][r.partition(":")[2]]["text"] for g in golds if g.get("required_propositions")
             for r in gold_refs(g)]
    have = set().union(*[_trigrams(x) for x in [_gold_text(g) for g in golds] + cited])
    hits = sorted(" ".join(x) for x in _trigrams(re.sub(r'"[^"]*"', " ", question)) & have)
    return hits if len(hits) >= QUESTION_LEAK_TRIGRAMS else []


def regold_revised(raw: list[dict], candidates: list[dict], batch_fn, dropped: list, spans: dict | None = None) -> list[dict]:
    """A question the review rewrote gets NEW gold: the gold written alongside the rewrite is discarded and the
    gold call is repeated for the final wording (`batch_fn(batch) -> gold entries`, the same gold_from_passages
    call). The new gold must pass the review itself (revised_question null); else the question is dropped.
    The first review is kept in the entry (it is what `revisions` reports). Gold is never reused for new wording.
    A rewrite that copies the gold's content (rewrite_leak, against both golds) is dropped."""
    by_q = {q["id"]: q for q in candidates}
    first = {g["question_id"]: g["question_review"] for g in raw if g["question_review"].get("revised_question")}
    if not first:
        return raw
    final = [{**by_q[k], "question": r["revised_question"].strip(), "source_referents": []} for k, r in first.items()]
    again = {g["question_id"]: g for b in batches(final, QF_GOLD_BATCH) for g in batch_fn(b)}
    out = []
    for g in raw:
        k = g["question_id"]
        if k not in first:
            out.append(g)
        elif k not in again:
            dropped.append({"question": k, "why": ["no gold for the rewritten question"]})
        elif hits := rewrite_leak(by_q[k]["question"], first[k]["revised_question"], [g, again[k]]):
            dropped.append({"question": k, "why": [f"the rewritten question states what the gold answers: {hits}"]})
        elif spans and (hits := question_leak(first[k]["revised_question"], [g, again[k]], spans)):
            dropped.append({"question": k, "why": [f"the rewritten question still copies the answer: {hits}"]})
        elif again[k]["question_review"].get("revised_question"):
            dropped.append({"question": k, "why": ["the rewritten question still failed the review: "
                                                   + "; ".join(again[k]["question_review"]["issues"])]})
        else:
            out.append({**again[k], "question_review": first[k]})
    return out


def _rewrite_leaking(raw: list[dict], candidates: list[dict], batch_fn, spans: dict, dropped: list) -> list[dict]:
    """Questions that passed the review but copy their own gold or cited passages (question_leak) get ONE rewrite
    through the existing path: the gold call is repeated with the copied phrases as `source_referents`, which forces a
    revised_question; regold_revised then writes new gold and checks the rewrite again. No rewrite -> dropped."""
    by_q = {q["id"]: q for q in candidates}
    leaks = {g["question_id"]: h for g in raw if not g["question_review"].get("revised_question")
             and (h := question_leak(by_q[g["question_id"]]["question"], [g], spans))}
    if not leaks:
        return raw
    again = {g["question_id"]: g for b in batches([{**by_q[k], "source_referents": h[:3]} for k, h in leaks.items()],
                                                  QF_GOLD_BATCH) for g in batch_fn(b)}
    out = []
    for g in raw:
        k = g["question_id"]
        if k not in leaks:
            out.append(g)
        elif k in again and again[k]["question_review"].get("revised_question"):
            out.append(again[k])
        else:
            dropped.append({"question": k, "why": [f"the question copies its own answer and was not rewritten: {leaks[k]}"]})
    return out


def generate_gold_qf(candidates: list[dict], papers: dict[str, str], study: dict, cfg: Config) -> dict:
    """{"gold": [...], "ledger": {...}, "dropped": [...]}: semantic gold with passage choices, batched; then Python
    builds the evidence records (exact span, quote, section, document hash) of the cited passages only."""
    spans = {pid: {x["id"]: x for x in P.passages(t)} for pid, t in papers.items()}
    block, points = numbered_papers(papers), {x["id"]: x for x in study_points(study)}
    dropped: list = []
    with ThreadPoolExecutor(cfg.workers) as ex:
        raw = [g for r in ex.map(lambda b: _qf_gold_batch(b, papers, block, spans, points, cfg, dropped),
                                 batches(candidates, QF_GOLD_BATCH)) for g in r]
    batch_fn = lambda b: _qf_gold_batch(b, papers, block, spans, points, cfg, dropped)          # noqa: E731
    raw = _rewrite_leaking(raw, candidates, batch_fn, spans, dropped)
    raw = regold_revised(raw, candidates, batch_fn, dropped, spans)
    order = {q["id"]: n for n, q in enumerate(candidates)}
    raw.sort(key=lambda g: order[g["question_id"]])
    ledger = qf_ledger(papers, raw, spans)
    by_q = {q["id"]: q for q in candidates}
    gold = [_qf_finish(g, by_q[g["question_id"]], ledger, points) for g in raw]
    cfg.record({"stage": "gold.dropped", "ok": True, "dropped": dropped})
    return {"gold": gold, "ledger": ledger, "dropped": dropped,
            "revisions": {g["question_id"]: g["question_review"] for g in raw}}


def gold_refs(g: dict) -> list[str]:
    """Every passage ref a raw gold entry cites: required propositions, essential qualifications, optional context."""
    items = list(g["required_propositions"]) + list(g.get("essential_qualifications") or []) + list(g.get("optional_context") or [])
    return [r for it in items for x in it["evidence_sets"] for r in x]


def qf_ledger(papers: dict[str, str], raw_gold: list[dict], spans: dict | None = None) -> dict:
    """Evidence records for every passage the gold cites (and nothing else)."""
    spans = spans or {pid: {x["id"]: x for x in P.passages(t)} for pid, t in papers.items()}
    docs = {pid: {"file": f"public/papers/{P.filename(pid)}", "sha256": sha(t), "chars": len(t),
                  "version": P.doc_version(t)} for pid, t in papers.items()}
    ledger = {"mode": QF_MODE, "documents": docs, "evidence": [], "occurrences": [], "problems": {},
              "repairs": [], "refs": {}}
    return add_refs(ledger, spans, [r for g in raw_gold for r in gold_refs(g)])


def add_refs(ledger: dict, spans: dict, refs: list[str]) -> dict:
    """Append evidence records for refs ("PaperX:P012") the ledger does not hold yet (exact span, quote, section)."""
    ids, docs = ledger["refs"], ledger["documents"]
    for ref in refs:
        if ref in ids:
            continue
        pid, _, pas = ref.partition(":")
        x = spans[pid][pas]
        ids[ref] = f"E{len(ids) + 1:03d}"
        ledger["evidence"].append({"id": ids[ref], "paper_id": pid, "passage": pas, "doc_version": docs[pid]["version"],
                                   "section": x["section"], "quote": x["text"], "start": x["start"], "end": x["end"],
                                   "sha256": docs[pid]["sha256"]})
    return ledger


def _qf_finish(g: dict, q: dict, ledger: dict, points: dict | None = None) -> dict:
    ref = ledger["refs"]
    to_ids = lambda sets: [list(dict.fromkeys(ref[r] for r in s)) for s in sets]          # noqa: E731
    props = [{"id": p["id"], "meaning": p["meaning"].strip(), "evidence_sets": to_ids(p["evidence_sets"])}
             for p in g["required_propositions"]]
    quals = [{"text": x["text"].strip(), "evidence_sets": to_ids(x["evidence_sets"])}
             for x in g.get("essential_qualifications") or []]
    optional = [{"text": x["text"].strip(), "evidence_sets": to_ids(x["evidence_sets"])}
                for x in g.get("optional_context") or []]
    low, options = papers_for_sets(props, ledger)
    out = {"question_id": q["id"], "category": q["category"], "reference_answer": g["reference_answer"].strip(),
           "verdict": g.get("verdict") if q["category"] in VERDICT_CATEGORIES else None,
           "required_propositions": props, "essential_qualifications": quals, "optional_context": optional,
           "qualifications": [x["text"] for x in quals],
           "unjustified_conclusions": list(g["unjustified_conclusions"]), "occurrences": list(q["targets"]),
           "min_papers": low, "papers_options": options}
    if (fid := _fidelity_papers(q, points or {})):
        out |= {"citing_paper": fid["citing_paper"], "cited_paper": fid["cited_paper"]}
    return out


# ---------------------------------------------------------------- one focused gold repair (question-first path)

_LEDGER_LOCK = threading.Lock()


def _raw_gold(g: dict, ref_of: dict[str, str]) -> dict:
    """A finished gold entry with evidence ids turned back into passage refs, as the gold prompt writes them."""
    to_refs = lambda sets: [[ref_of[i] for i in s] for s in sets]                          # noqa: E731
    out = {"question_id": g["question_id"], "answerable": True, "reference_answer": g["reference_answer"],
           "verdict": g.get("verdict"),
           "required_propositions": [{**p, "evidence_sets": to_refs(p["evidence_sets"])} for p in g["required_propositions"]],
           "essential_qualifications": [{**x, "evidence_sets": to_refs(x["evidence_sets"])}
                                        for x in g.get("essential_qualifications") or []],
           "optional_context": [{**x, "evidence_sets": to_refs(x["evidence_sets"])} for x in g.get("optional_context") or []],
           "unjustified_conclusions": g["unjustified_conclusions"]}
    return out


def repair_gold_qf(q: dict, g: dict, problem: str, papers: dict[str, str], ledger: dict, spans: dict, cfg: Config,
                   tag: str = "") -> tuple[dict | None, list[str]]:
    """ONE focused repair of a gold entry that failed a check. Input: the question, the current gold, the named
    problem and the numbered sections of the papers the gold cites (not the whole corpus). Returns (new finished
    gold, []) or (None, reasons). The ledger gets evidence records for newly cited passages."""
    ref_of = {v: k for k, v in ledger["refs"].items()}
    raw = _raw_gold(g, ref_of)
    cited = gold_refs(raw)
    wanted: dict[str, set[str]] = {}
    for r in cited:
        pid, _, pas = r.partition(":")
        wanted.setdefault(pid, set()).add(spans[pid][pas]["section"])
    view = "\n\n".join(f"=== {pid} ===\n{P.numbered(papers[pid], sections=secs)}" for pid, secs in sorted(wanted.items()))
    points = {}
    if g.get("citing_paper"):
        points = {"_att": {"role": "attribution", "paper": g["citing_paper"], "cites_paper": g["cited_paper"]}}
        q = {**q, "targets": ["_att"]}
    check_item = _qf_gold_item({q["id"]: q}, spans, points, review=False)

    def check(obj):
        if not isinstance(obj, dict):
            return ["expected one JSON object"]
        obj.setdefault("question_id", q["id"])
        return check_item(obj)

    try:
        obj = ask_json(cfg, f"repair_gold{tag}:{q['id']}", "repair_gold", check, effort="low", retries=0,
                       question={"question": q["question"], "category": q["category"]}, gold=raw, problem=problem,
                       passages=view)
    except StageError as e:
        if not (isinstance(e.details, dict) and e.details.get("fails")):
            raise
        return None, ["repair output failed the checks: " + "; ".join(e.details["fails"][:3])]
    if not obj["answerable"]:
        return None, ["repair found the question unanswerable: " + obj["reference_answer"]]
    with _LEDGER_LOCK:
        add_refs(ledger, spans, gold_refs(obj))
    return _qf_finish(obj, q, ledger, points), []
