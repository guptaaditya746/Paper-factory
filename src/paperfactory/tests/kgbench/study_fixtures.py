"""Small v2 plan/study fixtures and a prompt router for mocked Haiku replies (shared by the study tests)."""
from __future__ import annotations

import copy
import json

from paperfactory.kgbench import study as st

HEADS = {"plan": "Task: turn a research idea", "knowledge": "Task: write the shared knowledge",
         "review": "Task: review part", "repair": "Task: fix specific issues"}


def plan3() -> dict:
    papers = [{"id": "PaperA", "title": "A", "year": 2018, "role": "measures the effect", "contribution": "Measures X.",
               "method": "field experiment",
               "promises": [{"kind": "measured", "what": "yield with and without X"}]},
              {"id": "PaperB", "title": "B", "year": 2020, "role": "extends it", "contribution": "Extends A to Y.",
               "method": "case study",
               "promises": [{"kind": "conceptual", "what": "an interpretation of the extension"}]},
              {"id": "PaperC", "title": "C", "year": 2022, "role": "compares both", "contribution": "Compares A and B.",
               "method": "survey",
               "promises": [{"kind": "conceptual", "what": "a proposed comparison"}]}]
    links = [{"from": "PaperB", "to": "PaperA", "kind": "extends", "note": "builds on A"},
             {"from": "PaperC", "to": "PaperB", "kind": "compares", "note": "sets B beside C"},
             {"from": "PaperC", "to": "PaperA", "kind": "applies", "note": "uses A's method"}]
    return {"problem": "p", "approach": "mixed", "concepts": ["c"], "papers": papers, "links": links,
            "question_opportunities": ["q"]}


def prop(k: str, paper: str, typ: str = "Observation", status: str = "established", **kw) -> dict:
    return {"id": k, "type": typ, "statement": f"statement {k}", "paper": paper, "design": None, "scope": "s",
            "status": status, "relations": [], "attributes_to": None, "about": None, "fidelity": None, **kw}


def claim(k: str, paper: str, to: str, about: str, fidelity: str = "accurate") -> dict:
    return prop(k, paper, "AttributedClaim", "inferred", attributes_to=to, about=about, fidelity=fidelity)


def raw3() -> dict:
    """What Haiku would write for plan3: one experiment with a baseline in PaperA, claims for all three links."""
    ents = [{"id": f"N{i}", "kind": k, "name": n, "description": "d"} for i, (k, n) in
            enumerate([("method", "treated"), ("method", "control"), ("metric", "yield")], 1)]
    designs = [{"id": "X1", "paper": "PaperA", "kind": "field experiment", "description": "plots",
                "entities": ["N1", "N2", "N3"], "baseline": {"subject": "N2", "condition": "mean"}}]
    props = [prop("K01", "PaperA", "Motivation", "proposed"), prop("K02", "PaperA", "Method", "proposed", design="X1"),
             prop("K03", "PaperA", "Result", "established", design="X1"),
             prop("K04", "PaperA", "Limitation", "inferred", relations=[{"rel": "qualifies", "target": "K03"}]),
             prop("K05", "PaperB", "Contribution", "proposed"), prop("K06", "PaperB", "Observation"),
             claim("K07", "PaperB", "PaperA", "K03"),
             prop("K08", "PaperB", "Interpretation", "proposed", relations=[{"rel": "derivesFrom", "target": "K06"}]),
             prop("K09", "PaperC", "Method", "proposed"), prop("K10", "PaperC", "Observation"),
             claim("K11", "PaperC", "PaperB", "K05"), claim("K12", "PaperC", "PaperA", "K03"),
             prop("K13", "PaperA", "Observation"), prop("K14", "PaperC", "Interpretation", "proposed")]
    meas = [{"id": "V1", "design": "X1", "subject": "N2", "context": None, "condition": "mean", "measure": "N3",
             "value": 14.0},
            {"id": "V2", "design": "X1", "subject": "N1", "context": None, "condition": "mean", "measure": "N3",
             "value": 19.5}]
    return {"entities": ents, "designs": designs, "propositions": props, "measurements": meas}


def study3() -> dict:
    return st.finalize(raw3(), plan3(), "collection_001")


def taxonomy_plan() -> dict:
    papers = [{"id": "PaperA", "title": "A taxonomy", "year": 2016, "role": "proposes a category scheme",
               "contribution": "Proposes a scheme of metaphor categories.", "method": "conceptual analysis",
               "promises": [{"kind": "conceptual", "what": "a category scheme"}]},
              {"id": "PaperB", "title": "Applying it", "year": 2020, "role": "applies the scheme by hand",
               "contribution": "Applies the scheme to speeches and discusses borderline cases.",
               "method": "qualitative coding",
               "promises": [{"kind": "conceptual", "what": "an interpretation of borderline cases"}]}]
    return {"problem": "p", "approach": "conceptual", "concepts": [], "papers": papers,
            "links": [{"from": "PaperB", "to": "PaperA", "kind": "applies", "note": "uses the scheme"}],
            "question_opportunities": []}


def taxonomy_raw() -> dict:
    props = [prop("K01", "PaperA", "Definition", "proposed"), prop("K02", "PaperA", "Distinction", "proposed"),
             prop("K03", "PaperA", "Contribution", "proposed"), prop("K04", "PaperA", "Assumption", "proposed"),
             prop("K05", "PaperB", "Method", "proposed"), prop("K06", "PaperB", "Observation", "established"),
             claim("K07", "PaperB", "PaperA", "K02"), prop("K08", "PaperB", "Interpretation", "proposed")]
    return {"entities": [{"id": "N1", "kind": "category", "name": "dead metaphor", "description": "d"}],
            "designs": [], "propositions": props, "measurements": []}


class Router:
    """cfg.ask replacement: routes by the prompt's first line; handlers are callables prompt -> reply (str or obj)."""

    def __init__(self, **handlers):
        self.h = {k: (v if callable(v) else (lambda p, v=v: v)) for k, v in handlers.items()}
        self.calls: list[tuple[str, str | None]] = []

    def __call__(self, prompt: str, effort: str | None = None):
        for name, head in HEADS.items():
            if prompt.startswith(head):
                self.calls.append((name, effort))
                r = self.h[name](prompt)
                return r if isinstance(r, str) else json.dumps(r)
        raise AssertionError(f"no route for prompt starting {prompt[:60]!r}")

    def n(self, name: str) -> int:
        return sum(c[0] == name for c in self.calls)


def review_reply(*issues) -> dict:
    return {"issues": [{"kind": k, "targets": list(t), "detail": d} for k, t, d in issues]}


def pick(study: dict, k: str) -> dict:
    return copy.deepcopy(next(p for p in study["propositions"] if p["id"] == k))


def section(prompt: str, name: str, nxt: str):
    """JSON between '<name>:\\n' and '\\n\\n<nxt>' in a filled prompt."""
    body = prompt.split(f"\n{name}:\n", 1)[1].split(f"\n\n{nxt}", 1)[0]
    return json.loads(body)


def bad_props(prompt: str) -> list[str]:
    """Ids of under-review propositions whose statement starts with BAD (a mock reviewer's trigger)."""
    items = section(prompt, "ITEMS", "Status definitions")
    return [p["id"] for p in items["propositions"] if p["statement"].startswith("BAD")]


def bad_reviewer(prompt: str) -> dict:
    return review_reply(*[("conflict_unexplained", [k], f"{k} is bad") for k in bad_props(prompt)])
