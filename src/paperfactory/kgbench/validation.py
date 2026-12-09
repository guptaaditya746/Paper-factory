"""Benchmark validation for kgbench (CONTRACT section 7).

Per question: blind answer from all papers (question only), coverage comparison with the gold, an independent gold
judgement, one careful retry on disagreement, a closed-book guess, then Python duplicates. Python decides; Haiku
agreement is correlated evidence, not proof of validity.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import papers as P
from .benchmark import (JACCARD_MAX, VERDICTS, batches, ev_index, gold_problems, jaccard, papers_block, passage,
                        papers_for_sets, private_id_hits, repair_gold_qf, tokens, unsupported_answer_sentences,
                        unsupported_numbers)
from .llm import Config, StageError, ask_items, ask_json

COVERED = ("yes", "partly", "no")
CAVEAT = ("Agreement between Haiku calls is correlated evidence, not proof of validity. Kept questions passed "
          "Python checks (ids, evidence, set logic) and model checks; human review is still needed.")


def public_questions(questions: list[dict]) -> list[dict]:
    """The only fields that may appear in public/questions.json: id and question of kept questions. Categories
    stay private (they would hint at the answer type)."""
    return [{"id": q["id"], "question": q["question"]} for q in questions if q.get("status") == "kept"]


def locate(text: str, quote: str) -> int | None:
    """Start offset of quote in text: exact, else whitespace-normalised; None if absent."""
    if not quote.strip():
        return None
    i = text.find(quote)
    if i >= 0:
        return i
    words = list(re.finditer(r"\S+", text))
    qw = quote.split()
    for s in range(len(words) - len(qw) + 1):
        if [m.group() for m in words[s:s + len(qw)]] == qw:
            return words[s].start()
    return None


# ---------------------------------------------------------------- blind answering

BATCH = 5            # questions per blind-answer call; the judge call takes 4 (its items carry passages)


def _run_items(cfg: Config, stage: str, name: str, key: str, ids: list[str], check_item, retries: int | None = 0,
               **values) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """One batched Haiku call over items with ids. ({id: valid item}, {id: failures}). With retries=0 a malformed
    item fails alone (the caller asks for it again on its own); only infrastructure errors propagate."""
    try:
        good, bad = ask_items(cfg, stage, name, key, check_item, ident=lambda it: it.get("id"), expected=ids,
                              effort="low", retries=retries, **values)
    except StageError as e:
        if not (isinstance(e.details, dict) and e.details.get("fails")):
            raise
        return {}, {i: e.details["fails"] for i in ids}
    return {it["id"]: it for it in good}, {b["id"]: b["fails"] for b in bad}


def _one(stage: str, name: str, got: dict, why: dict, qid: str) -> dict:
    if qid not in got:
        raise StageError(stage, f"{name} failed for {qid}", {"fails": why.get(qid) or ["no entry returned"]})
    return got[qid]


def _check_answer(obj) -> list[str]:
    if not isinstance(obj, dict) or not isinstance(obj.get("answer"), str) or not obj["answer"].strip():
        return ["answer must be a non-empty string"]
    q = obj.get("quotes", [])
    if not (isinstance(q, list) and all(isinstance(x, dict) and isinstance(x.get("paper"), str)
                                       and isinstance(x.get("quote"), str) for x in q)):
        return ["quotes must be a list of {paper, quote} strings"]
    return [] if obj.get("verdict") in (*VERDICTS, None) else ["verdict must be supported, contradicted, insufficient_support or null"]


def _blind_item(papers: dict[str, str], obj: dict) -> dict:
    quotes = [{"paper": x["paper"], "quote": x["quote"],
               "found": locate(papers.get(x["paper"], ""), x["quote"]) is not None} for x in obj.get("quotes", [])]
    return {"answer": obj["answer"].strip(), "verdict": obj.get("verdict"), "quotes": quotes}


def blind_answers(papers: dict[str, str], qs: list[dict], cfg: Config, tag: str = "", size: int = BATCH,
                  retries: int | None = 0) -> dict[str, dict]:
    """{question id: {answer, verdict, quotes:[{paper, quote, found}]}} for the questions Haiku answered validly.
    Inputs: the papers given (all of them, except in the document-subset check) and the question texts. Nothing
    else (no gold, no category, no expected papers). Up to `size` questions share one call, which carries the
    papers once; each is to be answered on its own. A question that came back malformed is absent."""
    def one(batch):
        ids = [q["id"] for q in batch]
        got, _ = _run_items(cfg, f"blind{tag}:{ids[0]}", "blind_answer", "answers", ids, _check_answer, retries,
                            papers=papers_block(papers), questions=[{"id": q["id"], "question": q["question"]} for q in batch])
        return {i: _blind_item(papers, o) for i, o in got.items()}
    out: dict[str, dict] = {}
    with ThreadPoolExecutor(cfg.workers) as ex:
        for r in ex.map(one, batches(qs, size)):
            out |= r
    return out


def blind_answer(papers: dict[str, str], q: dict, cfg: Config, tag: str = "") -> dict:
    """{answer, verdict, quotes:[{paper, quote, found}]} for one question, with the bounded repairs; StageError
    (with `fails`) when it stays malformed."""
    stage = f"blind{tag}:{q['id']}"
    got, why = _run_items(cfg, stage, "blind_answer", "answers", [q["id"]], _check_answer, None,
                          papers=papers_block(papers), questions=[{"id": q["id"], "question": q["question"]}])
    return _blind_item(papers, _one(stage, "blind_answer", got, why, q["id"]))


# ---------------------------------------------------------------- comparison

def _compare_check(g: dict):
    ids = [p["id"] for p in g["required_propositions"]]

    def check(o):
        if not isinstance(o, dict) or not isinstance(o.get("coverage"), list):
            return ['expected {"id": .., "coverage": [..], "verdict_agreement": .., "contradicts_gold": ..}']
        f = []
        got = {c.get("id"): c.get("covered") for c in o["coverage"] if isinstance(c, dict)}
        f += [f"coverage for {i} must be yes, partly or no" for i in ids if got.get(i) not in COVERED]
        want = ("agree", "disagree") if g["verdict"] else ("not_applicable",)
        if o.get("verdict_agreement") not in want:
            f.append(f"verdict_agreement must be one of {list(want)}")
        if not isinstance(o.get("contradicts_gold"), bool):
            f.append("contradicts_gold must be true or false")
        return f
    return check


def _compare_item(g: dict, o: dict) -> dict:
    """Python adds `disagrees` (a `no`, a verdict mismatch or a contradiction) and `full` (all `yes`, verdict
    agrees, no contradiction)."""
    ids = [p["id"] for p in g["required_propositions"]]
    cov = {c["id"]: c["covered"] for c in o["coverage"] if c["id"] in ids}
    mismatch = o["verdict_agreement"] == "disagree"
    return {"coverage": cov, "verdict_agreement": o["verdict_agreement"], "contradicts_gold": o["contradicts_gold"],
            "disagrees": "no" in cov.values() or mismatch or o["contradicts_gold"],
            "full": all(v == "yes" for v in cov.values()) and not mismatch and not o["contradicts_gold"]}


def compare_many(rows: list[tuple[dict, dict, dict]], cfg: Config, tag: str = "", size: int = BATCH,
                 retries: int | None = 0) -> dict[str, dict]:
    """{question id: comparison} for rows (question, gold, answer). Up to `size` rows share a call; an item that
    came back malformed is absent."""
    def one(batch):
        ids = [q["id"] for q, _, _ in batch]
        gm = {q["id"]: g for q, g, _ in batch}
        got, _ = _run_items(cfg, f"compare{tag}:{ids[0]}", "compare_coverage", "results", ids,
                            lambda o: _compare_check(gm[o["id"]])(o) if isinstance(o, dict) and o.get("id") in gm else ["unknown item"],
                            retries,
                            items=[{"id": q["id"], "question": q["question"],
                                    "gold": {"required_propositions": [{"id": p["id"], "meaning": p["meaning"]}
                                                                       for p in g["required_propositions"]],
                                             "verdict": g["verdict"]},
                                    "answer": {"answer": a["answer"], "verdict": a.get("verdict")}} for q, g, a in batch])
        return {i: _compare_item(gm[i], o) for i, o in got.items()}
    out: dict[str, dict] = {}
    with ThreadPoolExecutor(cfg.workers) as ex:
        for r in ex.map(one, batches(rows, size)):
            out |= r
    return out


def compare_coverage(q: dict, g: dict, answer: dict, cfg: Config, tag: str = "") -> dict:
    """Per required proposition covered yes/partly/no, verdict agreement, contradiction (one item, with the
    bounded repairs; StageError with `fails` when it stays malformed)."""
    stage = f"compare{tag}:{q['id']}"
    ids = [q["id"]]
    got, why = _run_items(cfg, stage, "compare_coverage", "results", ids,
                          lambda o: _compare_check(g)(o) if isinstance(o, dict) else ["expected an object"], None,
                          items=[{"id": q["id"], "question": q["question"],
                                  "gold": {"required_propositions": [{"id": p["id"], "meaning": p["meaning"]}
                                                                     for p in g["required_propositions"]],
                                           "verdict": g["verdict"]},
                                  "answer": {"answer": answer["answer"], "verdict": answer.get("verdict")}}])
    return _compare_item(g, _one(stage, "compare_coverage", got, why, q["id"]))


def _judge_check(o) -> list[str]:
    if not isinstance(o, dict):
        return ["expected an object"]
    f = [f"{k} must be true or false" for k in ("unambiguous", "gold_supported_by_passages",
                                               "qualifications_needed_kept", "minimal") if not isinstance(o.get(k), bool)]
    nn = o.get("not_needed", [])
    if not (isinstance(nn, list) and all(isinstance(x, str) for x in nn)):
        f.append("not_needed must be a list of strings")
    return f


def _judge_input(q: dict, g: dict, passages: list[dict]) -> dict:
    keys = ("reference_answer", "verdict", "required_propositions",
            *(("essential_qualifications", "optional_context") if "essential_qualifications" in g else ("qualifications",)),
            "unjustified_conclusions")
    return {"id": q["id"], "question": q["question"], "gold": {k: g[k] for k in keys}, "passages": passages}


def _judge_item(o: dict) -> dict:
    return {k: o[k] for k in ("unambiguous", "gold_supported_by_passages", "qualifications_needed_kept", "minimal")} | {
        "not_needed": list(o.get("not_needed") or []), "note": str(o.get("note", ""))}


def judge_many(rows: list[tuple[dict, dict, list[dict]]], cfg: Config, tag: str = "", size: int = 4,
               retries: int | None = 0) -> dict[str, dict]:
    """{question id: judgement} for rows (question, gold, passages): independent check of each gold against its
    own passages (no blind answer in view). Up to `size` rows share a call; a malformed item is absent."""
    def one(batch):
        ids = [q["id"] for q, _, _ in batch]
        got, _ = _run_items(cfg, f"judge{tag}:{ids[0]}", "judge_gold", "results", ids, _judge_check, retries,
                            items=[_judge_input(q, g, ps) for q, g, ps in batch])
        return {i: _judge_item(o) for i, o in got.items()}
    out: dict[str, dict] = {}
    with ThreadPoolExecutor(cfg.workers) as ex:
        for r in ex.map(one, batches(rows, size)):
            out |= r
    return out


def judge_gold(q: dict, g: dict, passages: list[dict], cfg: Config, tag: str = "") -> dict:
    """Independent check of the gold against its own passages (one item, with the bounded repairs)."""
    stage = f"judge{tag}:{q['id']}"
    got, why = _run_items(cfg, stage, "judge_gold", "results", [q["id"]], _judge_check, None,
                          items=[_judge_input(q, g, passages)])
    return _judge_item(_one(stage, "judge_gold", got, why, q["id"]))


def judge_passages(g: dict, ledger: dict, papers: dict) -> list[dict]:
    """The passages a gold cites (required propositions, essential qualifications, optional context) with their
    paragraph as context. A paragraph that an earlier passage already carries is not sent again."""
    ev = ev_index(ledger)
    items = list(g["required_propositions"]) + list(g.get("essential_qualifications") or []) + list(g.get("optional_context") or [])
    ids = sorted({i for it in items for s in it["evidence_sets"] for i in s})
    out, seen = [], {}
    for i in ids:
        x = passage(ev[i], papers)
        key = (x["paper"], x["paragraph"])
        if key in seen:
            x["paragraph"] = f"same paragraph as {seen[key]}"
        else:
            seen[key] = x["id"]
        out.append(x)
    return out


def closed_book(candidates: list[dict], cfg: Config, size: int = 5) -> dict[str, dict]:
    """{question_id: {answer, verdict}}: a best-effort answer with no papers, batched."""
    def one(batch):
        ids = [q["id"] for q in batch]

        def check(o):
            if not isinstance(o, dict) or not isinstance(o.get("answers"), list):
                return ['expected {"answers": [..]}']
            f = [f"bad entry {n}" for n, a in enumerate(o["answers"]) if not (
                isinstance(a, dict) and isinstance(a.get("answer"), str) and a.get("verdict") in (*VERDICTS, None))]
            have = {a.get("id") for a in o["answers"] if isinstance(a, dict)}
            return f + [f"{i}: missing" for i in ids if i not in have]
        try:
            o = ask_json(cfg, f"closed_book:{ids[0]}", "closed_book", check, effort="low",
                         questions=[{"id": q["id"], "question": q["question"]} for q in batch])
        except StageError as e:
            if not (isinstance(e.details, dict) and e.details.get("fails")):
                raise
            cfg.event(f"closed_book:{ids[0]}", "unavailable", questions=ids)
            return {}                     # these questions get the flag closed_book_unavailable
        return {a["id"]: {"answer": a["answer"], "verdict": a.get("verdict")} for a in o["answers"] if a["id"] in ids}

    with ThreadPoolExecutor(cfg.workers) as ex:
        return {k: v for r in ex.map(one, batches(candidates, size)) for k, v in r.items()}


def duplicates(candidates: list[dict], threshold: float = JACCARD_MAX) -> list[tuple[str, str]]:
    """(earlier, later) pairs with token Jaccard above threshold."""
    return [(a["id"], b["id"]) for i, a in enumerate(candidates) for b in candidates[i + 1:]
            if jaccard(a["question"], b["question"]) > threshold]


# ---------------------------------------------------------------- one question

def _queue_entry(q: dict, g: dict, why: str, answers: list[dict]) -> dict:
    return {"question_id": q["id"], "question": q["question"], "category": q["category"], "why": why,
            "gold": {k: g.get(k) for k in ("reference_answer", "verdict", "required_propositions",
                                           "essential_qualifications", "qualifications")},
            "answers": answers}


# Flags that stop a release (the question goes to the review queue). Both say the gold itself is faulty: the judge
# found a caveat missing that the answer cannot do without, or the reference answer states things that no evidence
# item backs. The other flags are diagnostics of the blind answer, the closed-book guess or the paper count; they do
# not show a fault in the question or the gold.
BLOCKING_FLAGS = ("qualifications_incomplete", "answer_not_itemised", "evidence_numbers_missing")


def _blind_problem(first: dict, cmp1: dict) -> str:
    miss = [k for k, v in cmp1["coverage"].items() if v == "no"]
    return ("A reader who had all the papers answered the question differently from this gold.\n"
            f"Their answer: {first['answer']}\nPropositions their answer did not state: {miss}; "
            f"verdict disagreement: {cmp1['verdict_agreement'] == 'disagree'}; contradicts the gold: {cmp1['contradicts_gold']}.\n"
            "Check the passages. The gold may ask for something the question does not ask, or state something the passages do "
            "not support. The reader may also simply be wrong: then return the gold unchanged.")


def _validate_one(q: dict, g: dict, papers: dict, ledger: dict, closed: dict, cfg: Config, blind: dict | None = None,
                  ctx: dict | None = None, pre: dict | None = None) -> dict:
    """Returns {"status", "reasons", "flags", "detail", "queue", "gold"} for one question that has gold.

    Blind disagreement is a diagnostic, not a veto. Order: blind answer (independent of the gold), coverage
    comparison, judge of the gold against its own passages. Ambiguous question: rejected. Gold the passages do not
    support, or a blind answer that contradicts it, or one that omits a required proposition: ONE focused gold
    repair (question-first runs only), then a fresh comparison and judgement. Unsupported or contradicted after the
    repair: status "needs_review" in the private queue, never released. `pre` holds results that validate_benchmark
    already got in batched calls for the original gold ("cmp1", "judge1", "closed", by question id); a missing one
    is asked for here on its own. An omission that survives the repair of a
    gold the judge supports stays "kept" with the flag blind_incomplete (a valid hard question)."""
    out = {"status": "rejected", "reasons": [], "flags": [], "detail": {}, "queue": None, "gold": g}
    bad = gold_problems(g, q, ledger)
    if bad:
        out["reasons"].append("gold_invalid: " + "; ".join(bad))
        return out
    first = blind or blind_answer(papers, q, cfg)
    pre = pre or {}
    g0 = g
    cmp1 = pre.get("cmp1", {}).get(q["id"]) or compare_coverage(q, g, first, cfg)
    judged = pre.get("judge1", {}).get(q["id"]) or judge_gold(q, g, judge_passages(g, ledger, papers), cfg)
    out["detail"] = {"blind": first, "comparison": cmp1, "judge": judged}
    if not judged["unambiguous"]:
        out["reasons"].append("gold_ambiguous: " + judged["note"])
        return out
    problems = []
    bare = unsupported_answer_sentences(g) if "essential_qualifications" in g else []
    loose = unsupported_numbers(g, ledger, papers)
    if not judged["gold_supported_by_passages"]:
        problems.append("A check against the cited passages found: " + judged["note"])
    if bare:
        problems.append("These sentences of the reference answer are not stated by any required proposition, essential "
                        f"qualification or optional-context item, so they have no evidence: {bare}. Give each an "
                        "evidence-backed item, or delete the sentence.")
    if loose:
        problems.append("Numbers that the evidence of their item does not contain: " + "; ".join(loose) + ". Add the "
                        "passage that states the number to the same inner list, or take the number out of the item.")
    if not judged.get("minimal", True):
        problems.append("The gold asks for more than the question does. Items a check found not needed: "
                        f"{judged.get('not_needed') or 'see note'}. Note: {judged['note']} Apply the test to each of them "
                        "and move those that fail to optional_context.")
    if cmp1["contradicts_gold"] or cmp1["verdict_agreement"] == "disagree" or cmp1["disagrees"]:
        problems.append(_blind_problem(first, cmp1))
    problem = "\n".join(f"{n}. {x}" for n, x in enumerate(problems, 1)) if len(problems) > 1 else "".join(problems)
    if problem and ctx is not None:
        g2, why = repair_gold_qf(q, g, problem, papers, ctx["ledger"], ctx["spans"], cfg)
        out["detail"]["repair"] = {"problem": problem, "ok": g2 is not None, "why": why}
        if g2 is None or (bad := gold_problems(g2, q, ctx["ledger"])):
            out["detail"]["repair"]["why"] = why or bad
        else:
            out["flags"].append("gold_repaired")
            out["detail"]["repair"]["gold_before"] = g
            g = out["gold"] = g2
            cmp1 = compare_coverage(q, g, first, cfg, tag=".repaired")
            judged = judge_gold(q, g, judge_passages(g, ledger, papers), cfg, tag=".repaired")
            out["detail"] |= {"comparison": cmp1, "judge": judged}
            if not judged["unambiguous"]:
                out["reasons"].append("gold_ambiguous: " + judged["note"])
                return out
    if not judged["gold_supported_by_passages"]:
        why = "gold_unsupported: " + judged["note"]
        out |= {"status": "needs_review", "queue": _queue_entry(q, g, why, [{"attempt": 1, **first, "comparison": cmp1}])}   # the one repair did not settle it: a human decides
        out["reasons"].append(why)
        return out
    if cmp1["contradicts_gold"] or cmp1["verdict_agreement"] == "disagree":
        why = "blind_contradicts_gold: the blind answer contradicts a gold the judge supports"
        out["reasons"].append(why)
        out |= {"status": "needs_review", "queue": _queue_entry(q, g, why, [{"attempt": 1, **first, "comparison": cmp1}])}
        return out
    if not judged["qualifications_needed_kept"]:
        out["flags"].append("qualifications_incomplete")
    if not judged.get("minimal", True):           # still more than the question asks after the one repair: recorded,
        out["flags"].append("gold_not_minimal")   # released last (benchmark.select)
    if unsupported_numbers(g, ledger, papers):
        out["flags"].append("evidence_numbers_missing")
    if "essential_qualifications" in g and unsupported_answer_sentences(g):
        out["flags"].append("answer_not_itemised")
    if cmp1["disagrees"]:                         # omission only: diagnostic, the question stays
        out["flags"].append("blind_incomplete")
    if any(v == "partly" for v in cmp1["coverage"].values()):
        out["flags"].append("blind_partial_coverage")
    if any(not x["found"] for x in first["quotes"]):
        out["flags"].append("blind_quotes_not_found")
    if q["id"] in closed:
        cb = (pre.get("closed", {}).get(q["id"]) if g is g0 else None) or compare_coverage(q, g, closed[q["id"]], cfg, tag=".closed")
        out["detail"]["closed_book"] = {**closed[q["id"]], "comparison": cb}
        if cb["full"]:
            out["flags"].append("guessable")
    else:
        out["flags"].append("closed_book_unavailable")
    out["status"] = "kept"
    if blocked := [f for f in out["flags"] if f in BLOCKING_FLAGS]:
        why = "gold_not_releasable: " + ", ".join(blocked) + " (the gold is incomplete or states more than its evidence)"
        out |= {"status": "needs_review", "queue": _queue_entry(q, g, why, [{"attempt": 1, **first, "comparison": cmp1}])}
        out["reasons"].append(why)
    return out


def _validate_safe(q: dict, g: dict, papers: dict, ledger: dict, closed: dict, cfg: Config, blind: dict | None = None,
                   ctx: dict | None = None, pre: dict | None = None) -> dict:
    """One question's validation; a check call that fails its bounded repairs rejects only this question.
    Infrastructure errors (no `fails` in the details) still propagate."""
    try:
        return _validate_one(q, g, papers, ledger, closed, cfg, blind, ctx, pre)
    except StageError as e:
        if not (isinstance(e.details, dict) and e.details.get("fails")):
            raise
        return {"status": "rejected", "reasons": [f"validation_failed: {e}"], "flags": [], "detail": {}, "queue": None,
                "gold": g}


# ---------------------------------------------------------------- cross-paper dependence

def papers_of(g: dict, ledger: dict) -> list[str]:
    """Papers that hold evidence of this gold (any alternative): where relevant information is."""
    ev = ev_index(ledger)
    return sorted({ev[i]["paper_id"] for p in g["required_propositions"] for s in p["evidence_sets"] for i in s})


def best_single_paper(g: dict, ledger: dict) -> str:
    """The paper whose evidence alone completes the most required propositions (ties: first by name)."""
    ev = ev_index(ledger)
    count: Counter = Counter()
    for p in g["required_propositions"]:
        for pid in {next(iter({ev[i]["paper_id"] for i in s})) for s in p["evidence_sets"]
                    if len({ev[i]["paper_id"] for i in s}) == 1}:
            count[pid] += 1
    pool = count or Counter({x: 0 for x in papers_of(g, ledger)})
    return sorted(pool, key=lambda k: (-pool[k], k))[0]


def cross_paper_record(q: dict, g: dict, ledger: dict, single: dict | None = None) -> dict:
    """Three different facts: `relevant_in` (papers holding relevant text), `needed_to_answer` (several papers must be
    read to answer) and `needed_to_verify` (citation fidelity: the citing and the cited paper must both be read).
    `single` = the coverage comparison of a blind answer that saw only the best single paper (or None).
    needed_to_answer: "no" (one paper alone sufficed, or an evidence path of the gold lies in one paper), "yes", or
    "inconclusive" (the single-paper answer failed on a proposition whose evidence is inside that paper)."""
    rel = papers_of(g, ledger)
    fewest = papers_for_sets(g["required_propositions"], ledger)[0]          # the gold's own cheapest answer path
    rec = {"relevant_in": rel, "needed_to_verify": q["category"] == "citation_fidelity" and len(rel) > 1,
           "needed_to_answer": "no" if fewest <= 1 else "inconclusive", "tested_paper": None}
    if q["category"] == "citation_fidelity":
        rec["needed_to_answer"] = "not_applicable"
        return rec
    if single is None:
        return rec
    ev = ev_index(ledger)
    pid = single["paper"]
    rec["tested_paper"] = pid
    missing = [k for k, v in single["coverage"].items() if v != "yes"]
    inside = {p["id"] for p in g["required_propositions"]
              if any({ev[i]["paper_id"] for i in s} == {pid} for s in p["evidence_sets"])}
    if not missing and not single["contradicts"]:
        rec["needed_to_answer"] = "no"
    elif all(k not in inside for k in missing):
        rec["needed_to_answer"] = "yes"
    else:
        rec["needed_to_answer"] = "inconclusive"
    return rec


def _single_paper_check(q: dict, g: dict, papers: dict, ledger: dict, cfg: Config) -> dict:
    pid = best_single_paper(g, ledger)
    ans = blind_answer({pid: papers[pid]}, q, cfg, tag=".subset")
    cmp = compare_coverage(q, g, ans, cfg, tag=".subset")
    return {"paper": pid, "coverage": cmp["coverage"], "contradicts": cmp["contradicts_gold"], "answer": ans["answer"]}


# ---------------------------------------------------------------- near paraphrases

def _prop_match(a: dict, b: dict) -> bool:
    sa = {frozenset(s) for s in a["evidence_sets"]}
    if sa & {frozenset(s) for s in b["evidence_sets"]}:
        return True
    x, y = set(tokens(a["meaning"])), set(tokens(b["meaning"]))
    return bool(x | y) and len(x & y) / len(x | y) > 0.6


def near_paraphrase(a: dict, b: dict, ga: dict, gb: dict, share: float = 2 / 3) -> bool:
    """Same category and at least `share` of the later question's required propositions restate one of the earlier
    one's (same evidence set, or the same words). Shared evidence with a different line of reasoning is fine, and so
    is a different category."""
    if a["category"] != b["category"]:
        return False
    hits = sum(any(_prop_match(p, r) for r in ga["required_propositions"]) for p in gb["required_propositions"])
    return hits / len(gb["required_propositions"]) >= share


# ---------------------------------------------------------------- public files

PUBLIC_IDS = (r"\bPaper[A-Z]:P\d+", r"\bPaper[A-Z]\b")      # id shapes no ordinary text has; the run's own ids are added
PUBLIC_FIELDS = (r"\bmin_papers\b", r"\bpapers_options\b", r"\bverdict\b", r"\bcategory\b", r"\bevidence_sets?\b",
                 r"\brequired_propositions\b", r"\bneeded_to_answer\b", r"\bcross_paper\b")


def run_ids(pub: Path, gold: list[dict], ids: set[str] | None = None) -> set[str]:
    """The private ids of THIS run that are visible from the released files: evidence ids and occurrence ids of the
    gold, the paper labels (from the public paper file names), and `ids` if given. Shapes such as V1, P300, E171 or
    K12 are ordinary science terms and are not ids unless this run has that id."""
    out = set(ids or ())
    for g in gold:
        for k in ("required_propositions", "essential_qualifications", "optional_context"):
            out |= {i for x in g.get(k) or [] for s in x.get("evidence_sets") or [] for i in s}
        for o in g.get("occurrences") or []:
            out |= {o, o.rpartition(":")[2]}
        out |= {g[k] for k in ("citing_paper", "cited_paper") if g.get(k)}
    for f in (pub / "papers").glob("*.md") if (pub / "papers").exists() else ():
        out.add("".join(w.capitalize() for w in f.stem.split("_")))
    return {i for i in out if i and not (i.isalpha() and len(i) < 3)}


def check_public(pub: Path, gold: list[dict], ids: set[str] | None = None) -> list[str]:
    """Problems in the public question files: only `id` and `question` per question; no evidence location, paper
    label or id in a question; no sentence of any gold (reasoning hint) repeated in public text; and no gold field
    name, category, verdict or paper count in the other public text files (README). Words such as "category" are
    ordinary in a question and are not forbidden there."""
    import json
    real = run_ids(pub, gold, ids)
    f, text = [], ""
    qpath = pub / "questions.json"
    if qpath.exists():
        qs = json.loads(qpath.read_text(encoding="utf-8"))
        for q in qs:
            if set(q) != {"id", "question"}:
                f.append(f"public question {q.get('id')} has fields {sorted(q)}, only id and question are allowed")
        text = "\n".join(str(q.get("question", "")) for q in qs)
        for pat in PUBLIC_IDS + PUBLIC_FIELDS[:1]:
            if m := re.search(pat, text):
                f.append(f"public questions contain {m.group()!r}")
        f += [f"public questions contain the private id {i!r}" for i in private_id_hits(text, real)]
    other = "\n".join(p.read_text(encoding="utf-8") for p in sorted(pub.glob("*.md")))
    for pat in PUBLIC_IDS + PUBLIC_FIELDS:
        if m := re.search(pat, other):
            f.append(f"public text file contains {m.group()!r}")
    f += [f"public text file contains the private id {i!r}" for i in private_id_hits(other, real)]
    for g in gold:
        for t in [g.get("reference_answer", ""), *[p.get("meaning", "") for p in g.get("required_propositions", [])]]:
            if len(t) > 40 and t in text + other:
                f.append(f"public text repeats gold of {g.get('question_id')}")
    return f


def validate_benchmark(papers: dict[str, str], candidates: list[dict], gold: list[dict], ledger: dict,
                       cfg: Config) -> dict:
    """{"questions": [candidate + status/reasons/flags], "gold": [...], "report": {...}, "review_queue": [...],
    "ledger": ledger}. Questions without valid gold are rejected without calls. Duplicates and near paraphrases:
    the later one is rejected. The one gold repair may add evidence records;
    the returned ledger holds them."""
    gmap = {g["question_id"]: g for g in gold}
    pending = [q for q in candidates if q["id"] in gmap]
    ledger = copy.deepcopy(ledger)
    ctx = {"ledger": ledger, "spans": {pid: {x["id"]: x for x in P.passages(t)} for pid, t in papers.items()}}
    closed = closed_book(pending, cfg)
    ok = [q for q in pending if not gold_problems(gmap[q["id"]], q, ledger)]      # others are rejected without calls
    blinds = blind_answers(papers, ok, cfg)         # the blind answers do not depend on the gold

    def blind(q):                                   # a question whose batched answer was malformed: asked on its own
        try:
            blinds[q["id"]] = blind_answer(papers, q, cfg)
        except StageError as e:
            if not (isinstance(e.details, dict) and e.details.get("fails")):
                raise
    with ThreadPoolExecutor(cfg.workers) as ex:
        list(ex.map(blind, [q for q in ok if q["id"] not in blinds]))
    answered = [q for q in ok if q["id"] in blinds]
    pre = {"cmp1": compare_many([(q, gmap[q["id"]], blinds[q["id"]]) for q in answered], cfg),
           "judge1": judge_many([(q, gmap[q["id"]], judge_passages(gmap[q["id"]], ledger, papers)) for q in answered], cfg),
           "closed": compare_many([(q, gmap[q["id"]], closed[q["id"]]) for q in answered if q["id"] in closed], cfg,
                                  tag=".closed")}
    with ThreadPoolExecutor(cfg.workers) as ex:
        res = dict(zip((q["id"] for q in pending),
                       ex.map(lambda q: _validate_safe(q, gmap[q["id"]], papers, ledger, closed, cfg,
                                                       blinds.get(q["id"]), ctx, pre), pending)))
    final = {q["id"]: (res[q["id"]]["gold"] if q["id"] in res else None) for q in candidates}
    # cross-paper dependence of kept questions that intend several papers
    todo = [q for q in pending if res[q["id"]]["status"] == "kept" and final[q["id"]]["min_papers"] >= 2
            and q["category"] != "citation_fidelity"]
    with ThreadPoolExecutor(cfg.workers) as ex:
        checks = list(ex.map(lambda q: _safe_single(q, final[q["id"]], papers, ledger, cfg), todo))
    single = {q["id"]: c for q, c in zip(todo, checks)}
    for q in pending:
        r = res[q["id"]]
        if r["status"] != "kept":
            continue
        g = final[q["id"]] = dict(final[q["id"]])          # a copy: the caller's gold stays as it was
        g["cross_paper"] = cross_paper_record(q, g, ledger, single.get(q["id"]))
        if single.get(q["id"]):
            r["detail"]["single_paper_check"] = single[q["id"]]
        cp = g["cross_paper"]["needed_to_answer"]
        if g["min_papers"] >= 2 and cp == "no":       # the check showed one paper is enough: record that
            g["cross_paper"]["min_papers_from_evidence"] = g["min_papers"]
            g["min_papers"] = 1
            r["flags"].append("single_paper_sufficient")
        elif cp == "inconclusive" and g["min_papers"] >= 2:
            r["flags"].append("cross_paper_inconclusive")
        elif q["category"] == "synthesis" and len(g["cross_paper"]["relevant_in"]) < 2:
            r["flags"].append("synthesis_single_paper")
    rows, kept = [], []
    for q in candidates:
        r = res.get(q["id"]) or {"status": "rejected", "reasons": ["no_valid_gold"], "flags": [], "detail": {},
                                 "queue": None, "gold": None}
        if r["status"] == "kept":
            dup = next((k["id"] for k in kept if jaccard(k["question"], q["question"]) > JACCARD_MAX), None)
            par = next((k["id"] for k in kept if near_paraphrase(k, q, final[k["id"]], final[q["id"]])), None)
            if dup:
                r = {**r, "status": "rejected", "reasons": [f"duplicate: of {dup}"]}
            elif par:
                r = {**r, "status": "rejected", "reasons": [f"near_paraphrase: restates {par}"]}
            else:
                kept.append(q)
        rows.append({**q, "status": r["status"], "reasons": r["reasons"], "flags": r["flags"], "_r": r})
    queue = [r["_r"]["queue"] for r in rows if r["_r"]["queue"]]
    detail = {r["id"]: r.pop("_r")["detail"] for r in rows}
    gold_out = [final[q["id"]] for q in candidates if final[q["id"]]]
    return {"questions": rows, "gold": gold_out, "report": _report(rows, queue, detail), "review_queue": queue,
            "ledger": ledger}


def _safe_single(q: dict, g: dict, papers: dict, ledger: dict, cfg: Config) -> dict | None:
    try:
        return _single_paper_check(q, g, papers, ledger, cfg)
    except StageError as e:
        if not (isinstance(e.details, dict) and e.details.get("fails")):
            raise
        return None


def _report(rows: list[dict], queue: list[dict], detail: dict) -> dict:
    kept = [r for r in rows if r["status"] == "kept"]
    by_cat: dict[str, Counter] = {}
    for r in rows:
        by_cat.setdefault(r["category"], Counter())[r["status"]] += 1
    return {"counts": {"candidates": len(rows), "kept": len(kept),
                       "rejected": sum(r["status"] == "rejected" for r in rows),
                       "needs_review": sum(r["status"] == "needs_review" for r in rows), "queued": len(queue)},
            "rejected_by_reason": dict(Counter(x.split(":")[0] for r in rows if r["status"] != "kept"
                                               for x in r["reasons"])),
            "flags": dict(Counter(f for r in kept for f in r["flags"])),
            "by_category": {c: dict(v) for c, v in sorted(by_cat.items())},
            "statuses": {r["id"]: {k: r[k] for k in ("category", "question", "status", "reasons", "flags")} for r in rows},
            "per_question": detail, "caveat": CAVEAT}


def report_md(report: dict, candidates: list[dict], gold: list[dict]) -> str:
    c, byid = report["counts"], report["statuses"]
    gmap = {g["question_id"]: g for g in gold}
    L = ["# Benchmark validation report", "",
         f"{c['candidates']} candidates: {c['kept']} kept, {c['rejected']} rejected, {c['queued']} in the review queue.",
         "", "| category | kept | rejected |", "|---|---|---|"]
    L += [f"| {k} | {v.get('kept', 0)} | {v.get('rejected', 0)} |" for k, v in report["by_category"].items()]
    if report["rejected_by_reason"]:
        L += ["", "Rejections: " + ", ".join(f"{k} ({v})" for k, v in report["rejected_by_reason"].items())]
    if report["flags"]:
        L += ["", "Flags on kept questions: " + ", ".join(f"{k} ({v})" for k, v in report["flags"].items())]
    L += ["", "## Per question", ""]
    for qid, q in byid.items():
        g = gmap.get(qid, {})
        L.append(f"- {qid} [{q.get('category', '?')}] {q.get('status', '?')}: {q.get('question', '')}")
        L += [f"  - {x}" for x in q.get("reasons", []) + [f"flag: {f}" for f in q.get("flags", [])]]
        if g:
            L.append(f"  - min_papers {g['min_papers']}, verdict {g['verdict']}")
    L += ["", f"Caveat: {report['caveat']}"]
    return "\n".join(L) + "\n"
