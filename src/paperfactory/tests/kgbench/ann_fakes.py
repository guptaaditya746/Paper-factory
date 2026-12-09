"""A mocked Haiku for the ledger stage (verify_paper, check_support, classify_claims, repair_passages).

Routes by the first line of the prompt. It reads the passage ids from the numbered paper in the prompt, so the
replies stay valid after a local repair changed the text. Knobs are plain attributes; every prompt is kept."""
from __future__ import annotations

import json
import re

from paperfactory.kgbench import annotations as A
from paperfactory.kgbench import papers as P

HEADS = {"verify": "Task: for each planned statement", "support": "Task: judge from the passages",
         "classify": "Task: find the sentences of one paper", "repair": "Task: rewrite a few paragraphs"}
PASSAGE = re.compile(r"\[(P\d+)\] (.*?)(?=\s*\[P\d+\] |\n\n|\Z)", re.S)


def norm(text: str) -> str:
    return " ".join(text.split())


def shown_passages(prompt: str) -> dict[str, str]:
    """{passage id: normalised text} of the paper in a prompt (only passages that carry an id)."""
    body = prompt.split("Paper:\n<<<\n", 1)[1].rsplit("\n>>>", 1)[0]
    return {i: norm(t) for i, t in PASSAGE.findall(body)}


def find_id(passages: dict[str, str], quote: str) -> str | None:
    q = norm(quote)
    hit = [i for i, t in passages.items() if t == q] or [i for i, t in passages.items() if q in t]
    return hit[0] if hit else None


def best_id(passages: dict[str, str], quote: str) -> str | None:
    """The passage sharing most words with the quote (for real papers, where statements are not quoted verbatim)."""
    want = P._toks(quote)
    return max(passages, key=lambda i: len(want & P._toks(passages[i])), default=None)


class Fake:
    """Knobs (all optional):
    status{occ}, sets{occ: [[quote, ...], ...]} (default: one set holding the intended statement), est{(occ, n)},
    fid{occ} / fid_fn(occ, prompt), claims{pid: [{"quote": str | [str], "label", "claim", "conflicts_with"}]},
    classify_raw{pid: [raw items]}, rewrite(block dict) -> new text (default: unchanged),
    verify_hook(occ, item, prompt) -> item | None (None drops it), support_hook(occ, item) -> item | None."""

    def __init__(self, study: dict):
        self.study = study
        self.plans = {o["occurrence"]: o for p in study["papers"] for o in A.planned_occurrences(study, p["id"])}
        self.titles = {p["id"]: p["title"] for p in study["papers"]}
        self.status, self.sets, self.est, self.fid, self.claims, self.classify_raw = {}, {}, {}, {}, {}, {}
        self.fid_fn = self.rewrite = self.verify_hook = self.support_hook = None
        self.fuzzy = False                  # True: pick the passage with the best word overlap when no quote matches
        self.prompts = {k: [] for k in HEADS}
        self.efforts: list = []

    def __call__(self, prompt, effort=None):
        self.efforts.append(effort)
        for name, head in HEADS.items():
            if prompt.startswith(head):
                self.prompts[name].append(prompt)
                return json.dumps(getattr(self, name)(prompt))
        raise AssertionError("unexpected prompt " + prompt[:60])

    # -- verify_paper
    def verify(self, prompt):
        ps, out = shown_passages(prompt), []
        for lab, o in self.plans.items():
            if f'"occurrence": "{lab}"' not in prompt:
                continue
            st = self.status.get(lab, "full")
            sets = [] if st == "missing" else [[find_id(ps, q) or (best_id(ps, q) if self.fuzzy else "P999") for q in s]
                                               for s in self.sets.get(lab, [[o["intended"]]])]
            item = {"occurrence": lab, "status": st, "published_meaning": "says: " + o["intended"], "evidence_sets": sets}
            item = self.verify_hook(lab, item, prompt) if self.verify_hook else item
            if item is not None:
                out.append(item)
        return {"occurrences": out}

    # -- check_support
    def support(self, prompt):
        items = json.JSONDecoder().raw_decode(prompt.split("\nItems:\n")[1])[0]
        out = []
        for it in items:
            lab = it["occurrence"]
            r = {"occurrence": lab, "sets": [{"set": n, "establishes": self.est.get((lab, n), "yes"), "missing": None}
                                            for n in range(len(it["sets"]))], "published_fidelity": None}
            if "original" in it:
                v = self.fid_fn(lab, prompt) if self.fid_fn else self.fid.get(lab, self.plans[lab]["planned_fidelity"])
                r["published_fidelity"] = {"verdict": v, "reason": "because", "original_sets": [0]}
            r = self.support_hook(lab, r) if self.support_hook else r
            if r is not None:
                out.append(r)
        return {"items": out}

    # -- classify_claims
    def classify(self, prompt):
        ps = shown_passages(prompt)
        pid = next(p for p, t in self.titles.items() if f"# {t}" in prompt)
        prev = json.JSONDecoder().raw_decode(prompt.split("\nPrevious:\n")[1])[0]
        known = {p["claim"] for p in prev}
        mine = self.claims.get(pid, [])
        out = []
        for c in mine:
            quotes = [c["quote"]] if isinstance(c["quote"], str) else c["quote"]
            ids = [find_id(ps, q) for q in quotes]
            if c["claim"] not in known and all(ids):
                out.append({"passages": ["P9999"] if c.get("bad_ids") else ids, "claim": c["claim"], "label": c["label"],
                            "conflicts_with": c.get("conflicts_with")})
        shown_claims = {c["claim"]: c for c in mine}
        still = [{"n": p["n"], "still_present": bool(find_id(ps, (lambda q: q if isinstance(q, str) else q[0])(
            shown_claims[p["claim"]]["quote"])))} for p in prev]
        return {"previous": still, "claims": out + self.classify_raw.get(pid, [])}

    # -- repair_passages
    def repair(self, prompt):
        blocks = json.JSONDecoder().raw_decode(prompt.split("\nBlocks:\n")[1])[0]
        return {"blocks": [{"id": b["id"], "text": self.rewrite(b) if self.rewrite else b["text"]} for b in blocks]}


def docs_for(study: dict, overrides: dict | None = None) -> dict[str, str]:
    """Each paper: one paragraph per planned statement, so every statement is one passage."""
    out = {}
    for p in study["papers"]:
        ps = [q["statement"] for q in study["propositions"] if q["paper"] == p["id"]]
        out[p["id"]] = f"# {p['title']}\n\n## Body\n\n" + "\n\n".join(ps) + "\n"
    out.update(overrides or {})
    return out
