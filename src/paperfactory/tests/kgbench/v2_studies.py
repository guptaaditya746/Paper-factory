"""Small CONTRACT v2 study fixtures (section 2 shape) shared by the papers and annotations tests.

Illustrative fields only (agriculture, urban planning); nothing here is information retrieval."""
from __future__ import annotations

import copy


def prop(kid, typ, statement, paper, status="established", rels=(), design=None, scope="", **attr):
    return {"id": kid, "type": typ, "statement": statement, "paper": paper, "design": design, "scope": scope,
            "status": status, "relations": [{"rel": r, "target": t} for r, t in rels],
            "attributes_to": attr.get("attributes_to"), "about": attr.get("about"), "fidelity": attr.get("fidelity")}


def paper(pid, title, year, cites=(), role="", contribution="", method="", promises=()):
    return {"promises": [{"kind": k, "what": f"its {k} content"} for k in promises], "id": pid, "title": title, "year": year, "role": role or "r", "contribution": contribution or "c",
            "method": method or "m", "cites": list(cites)}


def experimental() -> dict:
    """Two papers. PaperA: field experiment with a baseline, two contexts, numeric and text measures, derived.
    PaperB cites PaperA: an accurate attribution about the hypothesis K05 (PaperB:K12) and an intentionally
    overstated one about the result K03 (PaperB:K13)."""
    ent = [("N1", "method", "Drip irrigation", "Water delivered at the root zone through tubes."),
           ("N2", "method", "Flood irrigation", "Whole-field flooding, the usual practice."),
           ("N3", "measure", "Yield (t/ha)", "Harvested tomato mass per hectare."),
           ("N4", "site", "Site Alpha", "A clay-soil field."), ("N5", "site", "Site Beta", "A sandy field."),
           ("N6", "measure", "Water use (m3)", "Water applied per season."),
           ("N7", "measure", "Dominant weed type", "Most common weed observed.")]
    ms = [("V1", "N2", "N4", "N3", 4.0), ("V2", "N1", "N4", "N3", 5.2), ("V3", "N2", "N5", "N3", 3.0),
          ("V4", "N1", "N5", "N3", 3.6), ("V5", "N2", None, "N6", 900), ("V6", "N1", None, "N6", 600),
          ("V7", "N2", None, "N7", "grasses"), ("V8", "N1", None, "N7", "broadleaf")]
    return {
        "id": "collection_exp",
        "papers": [paper("PaperA", "Drip Irrigation and Tomato Yield", 2022, role="first field trial",
                         contribution="Measures yield and water use of drip irrigation against flooding.",
                         method="field experiment", promises=["measured"]),
                   paper("PaperB", "Irrigation Choices Revisited", 2023, cites=["PaperA"], role="follow-up",
                         contribution="Tests whether the yield gain holds at a third site.", method="field experiment")],
        "links": [{"from": "PaperB", "to": "PaperA", "kind": "extends", "note": "adds a third site"}],
        "entities": [{"id": i, "kind": k, "name": n, "description": d} for i, k, n, d in ent],
        "designs": [{"id": "X1", "paper": "PaperA", "kind": "field experiment",
                     "description": "Paired plots at two sites over one season, 48 plots in all. Each plot got one method.",
                     "entities": ["N1", "N2", "N4", "N5"], "baseline": {"subject": "N2", "condition": "standard"}}],
        "propositions": [
            prop("K01", "ResearchQuestion", "Does drip irrigation raise tomato yield compared with flooding?", "PaperA"),
            prop("K02", "Method", "Plots were paired across two sites, 48 plots in all.", "PaperA", "proposed", design="X1"),
            prop("K03", "Result", "Drip irrigation raised yield by 1.2 t/ha at Site Alpha.", "PaperA", design="X1",
                 rels=[("supports", "K05")]),
            prop("K04", "Result", "At Site Beta the gain was only 0.6 t/ha.", "PaperA", design="X1",
                 rels=[("qualifies", "K03")]),
            prop("K05", "Hypothesis", "Better root oxygenation explains the gain.", "PaperA", "hypothesised",
                 rels=[("competesWith", "K07")]),
            prop("K06", "Limitation", "Only two sites and one season were studied.", "PaperA", "established"),
            prop("K07", "Hypothesis", "Lower weed pressure explains the gain.", "PaperA", "hypothesised",
                 rels=[("competesWith", "K05")]),
            prop("K11", "Result", "At a third site, drip irrigation raised yield by 0.9 t/ha.", "PaperB",
                 rels=[("supports", "K03"), ("qualifies", "K04")]),
            prop("K12", "AttributedClaim", "The earlier trial suggested better root oxygenation as the explanation.", "PaperB",
                 "established", attributes_to="PaperA", about="K05", fidelity="accurate"),
            prop("K13", "AttributedClaim", "The earlier trial showed that drip irrigation always raises yield.", "PaperB",
                 "established", attributes_to="PaperA", about="K03", fidelity="overstated"),
            prop("K14", "Limitation", "The third site had a single season of data.", "PaperB"),
            prop("K15", "Interpretation", "The gain seems to depend on soil type.", "PaperB", "inferred",
                 rels=[("derivesFrom", "K11")]),
        ],
        "measurements": [{"id": i, "design": "X1", "subject": s, "context": c, "condition": "standard" if s == "N2" else "treated",
                          "measure": m, "value": v} for i, s, c, m, v in ms],
        "derived": [{"id": "D1", "kind": "difference", "design": "X1", "measure": "N3", "context": "N4",
                     "inputs": ["V2", "V1"], "baseline": "V1", "value": 1.2},
                    {"id": "D2", "kind": "difference", "design": "X1", "measure": "N3", "context": "N5",
                     "inputs": ["V4", "V3"], "baseline": "V3", "value": 0.6},
                    {"id": "D3", "kind": "difference", "design": "X1", "measure": "N6", "context": None,
                     "inputs": ["V6", "V5"], "baseline": "V5", "value": -300.0}],
    }




def conceptual() -> dict:
    """A taxonomy study: no designs, no measurements, no derived. Definitions, Distinctions, refines/disputes."""
    return {
        "id": "collection_concept",
        "papers": [paper("PaperC", "A Taxonomy of Public Spaces", 2019, role="proposes a taxonomy",
                         contribution="Proposes four categories of public space.", method="conceptual analysis", promises=["conceptual"]),
                   paper("PaperD", "Rethinking Plazas and Parks", 2021, cites=["PaperC"], role="refinement and critique",
                         contribution="Refines one category and disputes another.", method="conceptual analysis",
                         promises=["synthesis"])],
        "links": [{"from": "PaperD", "to": "PaperC", "kind": "refines", "note": "splits the plaza category"},
                  ],
        "entities": [], "designs": [], "measurements": [], "derived": [],
        "propositions": [
            prop("K21", "Definition", "A plaza is a paved public space bounded by buildings.", "PaperC", "proposed"),
            prop("K22", "Definition", "A park is a public space dominated by vegetation.", "PaperC", "proposed"),
            prop("K23", "Distinction", "Plazas differ from parks in surface material, not in size.", "PaperC", "proposed",
                 rels=[("refines", "K21")]),
            prop("K24", "Assumption", "Every public space belongs to exactly one category.", "PaperC", "proposed"),
            prop("K31", "Distinction", "Plazas split into civic plazas and transit plazas.", "PaperD", "proposed",
                 rels=[("refines", "K21")]),
            prop("K32", "Interpretation", "The one-category assumption fails for waterfront promenades.", "PaperD",
                 "inferred", rels=[("contradicts", "K24")]),
            prop("K33", "AttributedClaim", "The earlier taxonomy defined a plaza as a paved space bounded by buildings.", "PaperD",
                 "established", attributes_to="PaperC", about="K21", fidelity="accurate"),
            prop("K34", "Limitation", "The split rests on a handful of well-known cities.", "PaperD", "established",
                 rels=[("qualifies", "K31")]),
        ],
    }


def overstated() -> dict:
    """A small study whose only attribution is intentionally overstated."""
    s = copy.deepcopy(conceptual())
    s["id"] = "collection_over"
    s["propositions"] = [p for p in s["propositions"] if p["id"] != "K33"] + [
        prop("K35", "AttributedClaim", "The earlier taxonomy proved that no public space can be mixed.", "PaperD", "established",
             attributes_to="PaperC", about="K24", fidelity="overstated")]
    return s
