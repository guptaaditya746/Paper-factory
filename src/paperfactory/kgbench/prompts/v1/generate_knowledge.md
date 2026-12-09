Task: write the scientific knowledge that a small collection of related papers will contain, as structured data.
This is the knowledge only (what the papers claim and found), not the paper text.

Input: the PLAN (problem, hypotheses, papers with years, relations, experiments). Keep its paper ids, years,
titles, kinds and experiment ids.

PLAN:
{{plan}}

Output: JSON only, exactly this shape (no "id" for the collection, no "derived"; code adds them).
{"papers": [{"id": "PaperA", "title": "string", "year": 2019, "kind": "string", "contribution": "string",
             "cites": ["ids of earlier papers only"]}],
 "entities": [{"id": "M1", "kind": "method|system|collection|metric", "name": "string", "description": "string"}],
 "experiments": [{"id": "X1", "paper": "PaperA", "description": "string", "conditions": ["string"],
                  "systems": ["entity ids"], "collections": ["entity ids"], "metric": "entity id or null"}],
 "propositions": [{"id": "K01", "type": "see types", "statement": "one plain sentence", "paper": "PaperA",
                   "experiment": "X1 or null", "scope": "string",
                   "relations": [{"rel": "supports|contradicts|qualifies|extends|derivesFrom|motivates|tests|investigates",
                                  "target": "K03"}],
                   "attributes_to": "paper id or null", "about": "proposition id or null",
                   "fidelity": "accurate|overstated|inaccurate or null",
                   "status": "tested|hypothesised|inferred|uncertain"}],
 "results": [{"id": "V1", "experiment": "X1", "system": "entity id", "collection": "entity id",
              "condition": "string", "metric": "entity id", "value": 0.0}]}

Types: ResearchObjective, ResearchMotivation, Method, ExperimentalCondition, Assumption, Hypothesis, Observation,
Result, Interpretation, Limitation, AttributedClaim.

What each type means and its usual status
- Observation / Result: what was measured or seen. status "tested".
- Hypothesis: a proposed explanation. status "hypothesised", or "tested" only if an experiment actually tests it.
- Interpretation: an explanation drawn from the data. status "inferred" (or "uncertain" if weak).
- Assumption, Method, ExperimentalCondition, ResearchObjective, ResearchMotivation: use "tested" only if measured,
  otherwise "hypothesised" for assumptions that are not checked; use "uncertain" when the paper itself is unsure.
- Limitation: a stated weakness. status "tested" if it was checked, else "uncertain".
- AttributedClaim: a sentence in a later paper about what an earlier paper claimed. status "inferred" or "uncertain".

Required content
1. About 10 to 16 propositions per paper (each proposition's "paper" is the paper that states it).
2. Keep these apart: observed (Observation/Result), tested (an experiment checked it), hypothesised (proposed only),
   inferred (concluded from other statements), uncertain (the paper is unsure), attributed (what one paper says another said).
3. Every paper that cites an earlier paper has at least one AttributedClaim: attributes_to is the earlier cited paper,
   "about" is the id of the earlier paper's real proposition it describes, "fidelity" is set.
   Across the whole collection: at least one AttributedClaim with fidelity "accurate" and at most one with
   "overstated" or "inaccurate" (a deliberate misreading, for example turning "may" into "does", or dropping a condition).
   Non-attributed propositions have attributes_to, about and fidelity set to null.
4. At least two competing Hypotheses (different explanations of the same finding), and at least one Limitation that
   stops a causal conclusion (for example a confounded comparison or a missing control).
5. Lack of support for a hypothesis is not contradiction. A hypothesis that was not tested is not false.
   A correlation is not stated as a cause unless an experiment isolates the cause.
6. Use relations to link propositions (a Result "supports" or "contradicts" a Hypothesis, a Limitation "qualifies" a
   Result, an Interpretation "derivesFrom" an Observation). Targets are proposition ids that exist.
7. Numbers only where natural. "results" may be small or empty. Each result is one number for one system,
   collection, condition and metric. Results of the same experiment, collection and metric are comparable.
   Where a Result proposition reports numbers, make them agree with the "results" list; never state a difference
   that is not computable from the results.
8. Proposition ids K01, K02, ... unique across the collection. Entity ids M1.., experiment ids as in the plan, result ids V1...
9. Invented systems, names and numbers only. No real authors, institutions or citations.

Illustration only (another field; fragment): {"id":"K04","type":"Hypothesis","statement":"The yield gain comes from
reduced evaporation.","paper":"PaperA","experiment":null,"scope":"field trials","relations":[],"attributes_to":null,
"about":null,"fidelity":null,"status":"hypothesised"}
