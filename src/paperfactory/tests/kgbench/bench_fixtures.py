"""Small fixtures for the benchmark/validation tests: papers as markdown, a v2 ledger (CONTRACT 5), a v2 study (2).

EXP is an experimental collection (compost trials, numbers). CONC is a conceptual one (a taxonomy, no numbers).
"""
from __future__ import annotations

import json

TA = """# Aeration and Compost Maturity

## Abstract

We test turning schedules in kitchen-waste compost.

## Results

Turning the piles twice a week raised the germination index to 0.82, against 0.61 for unturned piles.

Piles with added biochar reached maturity nine days sooner than plain piles.

## Limitations

Only one feedstock, kitchen waste, was tested.
"""
TB = """# Biochar Compost on Farm Residues

## Related work

Earlier work found that turning raised the germination index, and so turning always yields mature compost.

## Results

With agricultural residue as feedstock, biochar piles reached maturity in 20 days.

## Discussion

Moisture was not controlled in the second trial.
"""
EXP_PAPERS = {"PaperA": TA, "PaperB": TB}

QUOTES = {
    "E001": ("PaperA", "Results", "Turning the piles twice a week raised the germination index to 0.82, against 0.61 for unturned piles."),
    "E002": ("PaperA", "Results", "Piles with added biochar reached maturity nine days sooner than plain piles."),
    "E003": ("PaperA", "Limitations", "Only one feedstock, kitchen waste, was tested."),
    "E004": ("PaperB", "Results", "With agricultural residue as feedstock, biochar piles reached maturity in 20 days."),
    "E005": ("PaperB", "Related work", "turning always yields mature compost"),
    "E006": ("PaperB", "Discussion", "Moisture was not controlled in the second trial."),
}


def _evidence(papers: dict, quotes: dict) -> list[dict]:
    out = []
    for eid, (pid, sec, quote) in quotes.items():
        s = papers[pid].index(quote)
        out.append({"id": eid, "paper_id": pid, "section": sec, "quote": quote, "start": s, "end": s + len(quote),
                    "sha256": "h-" + pid})
    return out


def occ(oc, pid, kid, role, meaning, sets, verified=True, about=None, to=None, fid=None, planned=None):
    return {"occurrence": oc, "knowledge_id": kid, "paper_id": pid, "role": role,
            "intended": "PLANNED-SECRET " + meaning, "published_meaning": meaning,
            "status": "full" if verified else "partial", "evidence_sets": sets,
            "support": [{"set": s, "establishes": "yes" if verified else "partly", "missing": None} for s in sets],
            "sufficient_sets": sets if verified else [], "verified": verified, "about": about, "attributes_to": to,
            "planned_fidelity": planned, "published_fidelity": fid}


EXP_LEDGER = {
    "documents": {p: {"file": f"public/papers/{p.lower()}.md", "sha256": "h-" + p, "chars": len(t)}
                  for p, t in EXP_PAPERS.items()},
    "evidence": _evidence(EXP_PAPERS, QUOTES),
    "occurrences": [
        occ("PaperA:K01", "PaperA", "K01", "original", "Turning twice a week raised the germination index from 0.61 to 0.82.", [["E001"]]),
        occ("PaperA:K02", "PaperA", "K02", "original", "Biochar piles matured nine days sooner.", [["E002"]]),
        occ("PaperA:K03", "PaperA", "K03", "original", "Only kitchen waste was tested.", [["E003"]]),
        occ("PaperB:K11", "PaperB", "K11", "original", "Biochar piles on agricultural residue matured in 20 days.", [["E004"]]),
        occ("PaperB:K12", "PaperB", "K12", "attribution", "Turning always yields mature compost.", [["E005"]],
            about="K01", to="PaperA", planned="overstated",
            fid={"verdict": "overstated", "reason": "always is stronger than the trial shows", "original_sets": [["E001"]]}),
        occ("PaperB:K13", "PaperB", "K13", "original", "Moisture was not controlled.", [["E006"]], verified=False),
    ],
    "unplanned": [], "repairs": [],
}

EXP_STUDY = {
    "id": "collection_001",
    "papers": [{"id": "PaperA", "title": "Aeration and Compost Maturity", "year": 2020, "role": "first trial",
                "contribution": "tests turning", "method": "field trial", "cites": []},
               {"id": "PaperB", "title": "Biochar Compost on Farm Residues", "year": 2022, "role": "follow-up",
                "contribution": "tests biochar", "method": "field trial", "cites": ["PaperA"]}],
    "links": [{"from": "PaperB", "to": "PaperA", "kind": "extends", "note": "adds biochar"}],
    "entities": [{"id": "N1", "kind": "method", "name": "turning", "description": "d"}],
    "designs": [{"id": "X1", "paper": "PaperA", "kind": "field trial", "description": "d", "entities": ["N1"],
                 "baseline": None}],
    "propositions": [{"id": "K01", "type": "Result", "statement": "s", "paper": "PaperA", "design": "X1", "scope": "",
                      "status": "established", "relations": [], "attributes_to": None, "about": None, "fidelity": None}],
    "measurements": [{"id": "V1", "design": "X1", "subject": "N1", "context": None, "condition": "c",
                      "measure": "N1", "value": 0.82}],
    "derived": [],
}
EXP_PLAN = {"question_opportunities": ["compare what the two papers say about biochar", "is the citation of turning fair"]}

# ---- conceptual collection: no numbers

CA = """# A Taxonomy of Seed Dispersal Strategies

## Abstract

We propose a taxonomy that sorts dispersal strategies by the agent that moves the seed.

## The scheme

Wind dispersal, animal dispersal and gravity dispersal are the three top-level classes of the scheme.

An animal-dispersed seed is one whose movement depends on an animal carrying or eating it.

## Scope

The scheme covers terrestrial flowering plants only.
"""
CB = """# Refining the Dispersal Taxonomy

## Review of the scheme

The earlier taxonomy treats dispersal by animals as a single class, which hides the difference between seeds that are eaten and seeds that cling to fur.

## Proposal

We split animal dispersal into ingestion-based and attachment-based dispersal.
"""
CONC_PAPERS = {"PaperX": CA, "PaperY": CB}
CQUOTES = {
    "E101": ("PaperX", "The scheme", "Wind dispersal, animal dispersal and gravity dispersal are the three top-level classes of the scheme."),
    "E102": ("PaperX", "The scheme", "An animal-dispersed seed is one whose movement depends on an animal carrying or eating it."),
    "E103": ("PaperX", "Scope", "The scheme covers terrestrial flowering plants only."),
    "E104": ("PaperY", "Review of the scheme", "The earlier taxonomy treats dispersal by animals as a single class, which hides the difference between seeds that are eaten and seeds that cling to fur."),
    "E105": ("PaperY", "Proposal", "We split animal dispersal into ingestion-based and attachment-based dispersal."),
}
CONC_LEDGER = {
    "documents": {p: {"file": f"public/papers/{p.lower()}.md", "sha256": "h-" + p, "chars": len(t)}
                  for p, t in CONC_PAPERS.items()},
    "evidence": _evidence(CONC_PAPERS, CQUOTES),
    "occurrences": [
        occ("PaperX:K01", "PaperX", "K01", "original", "The scheme has three top-level classes: wind, animal, gravity.", [["E101"]]),
        occ("PaperX:K02", "PaperX", "K02", "original", "An animal-dispersed seed depends on an animal carrying or eating it.", [["E102"]]),
        occ("PaperX:K03", "PaperX", "K03", "original", "The scheme covers terrestrial flowering plants only.", [["E103"]]),
        occ("PaperY:K11", "PaperY", "K11", "attribution", "The earlier taxonomy lumps all animal dispersal into one class.", [["E104"]],
            about="K01", to="PaperX", planned="accurate",
            fid={"verdict": "accurate", "reason": "the scheme has one animal class", "original_sets": [["E101"]]}),
        occ("PaperY:K12", "PaperY", "K12", "original", "Animal dispersal splits into ingestion-based and attachment-based.", [["E105"]]),
    ],
    "unplanned": [], "repairs": [],
}
CONC_STUDY = {"id": "collection_002",
              "papers": [{"id": "PaperX", "title": "t", "year": 2019, "role": "r", "contribution": "c", "method": "m", "cites": []},
                         {"id": "PaperY", "title": "t2", "year": 2021, "role": "r", "contribution": "c2", "method": "m", "cites": ["PaperX"]}],
              "links": [{"from": "PaperY", "to": "PaperX", "kind": "refines", "note": "n"}],
              "entities": [], "designs": [], "measurements": [], "derived": [],
              "propositions": [{"id": "K01", "type": "Definition", "statement": "s", "paper": "PaperX", "design": None,
                                "scope": "", "status": "proposed", "relations": [], "attributes_to": None, "about": None,
                                "fidelity": None}]}
CONC_PLAN = {"question_opportunities": ["how the second paper changes the scheme"]}


def reply(obj) -> str:
    return json.dumps(obj)
