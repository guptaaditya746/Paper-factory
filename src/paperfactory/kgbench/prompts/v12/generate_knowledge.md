Task: write the shared knowledge behind a collection of related scientific papers: entities, designs, propositions and measurements. Later, one paper will be written from each paper's part of this knowledge.

Inputs
- PLAN: the research problem, the approach, the papers (with role, contribution, method, promises) and the links between them. A link means "from cites to".
- OPTIONS: user wishes as JSON. They are the ONLY source of intentional non-accurate attributions (see rule 6).

PLAN:
{{plan}}

OPTIONS:
{{options}}

Output: JSON only, exactly this shape. Do not write papers, links, derived values or ids of papers.
{"entities": [{"id": "N1", "kind": "free text: method, dataset, annotator group, category, theory, metric...", "name": "string", "description": "string"}],
 "designs": [{"id": "X1", "paper": "PaperA", "kind": "free text: experiment, annotation study, case study, conceptual analysis...", "description": "string",
              "entities": ["N1"], "baseline": {"subject": "N1", "condition": "string"} or null}],
 "propositions": [{"id": "K01", "type": "one of the types", "statement": "one plain sentence", "paper": "PaperA", "design": "X1" or null,
                   "scope": "where it holds", "status": "one of the statuses",
                   "relations": [{"rel": "one of the relations", "target": "K03"}],
                   "attributes_to": null, "about": null, "fidelity": null}],
 "measurements": [{"id": "V1", "design": "X1", "subject": "N1", "context": "N2" or null, "condition": "string", "measure": "N3", "value": 0.5}]}

Types (a proposition has exactly one):
{{types}}

Statuses:
{{statuses}}

Relations (between two propositions; the target is another proposition's id):
{{relations}}

Fidelity (AttributedClaim only):
{{fidelities}}

Rules
1. Follow the plan. Each paper's propositions must fit its role, contribution and method. Do not give a paper more than its method supports.
2. Each paper delivers its promises, and nothing forces any other shape. What a promise needs:
   - measured: a design of the paper with measurements, and at least one Result or Observation tied to that design (`design` set) with status established, refuted or inconclusive. Negative and inconclusive results are fine.
   - qualitative: a design of the paper (the cases or material), at least one Observation tied to it, and at least one Interpretation. No measurements needed.
   - conceptual: at least one Definition or Distinction, or a proposed Hypothesis or Interpretation. No design needed.
   - synthesis: AttributedClaims about the cited papers, and an own Interpretation or Result with relations to the cited or attributed statements.
   Promise kinds:
{{promise_kinds}}
   A paper without a measured promise needs no measurements; a paper without designs in its method needs no designs. Hypotheses, limitations and contradictions are allowed where they fit; none is required.
3. Each paper has 4 to 20 propositions; 8 to 14 is typical. Ids K01, K02, ... are unique across the whole study. Entity ids N1..., design ids X1..., measurement ids V1....
4. Write what the paper does as Contribution or Method propositions. A contribution is what the paper adds; it is not a claim that something is proven.
5. Choose each status from the definitions above, by what the paper itself shows. Examples: a category scheme the paper puts forward is `proposed`; a result shown by the paper's data is `established`; a question the paper leaves for later is `open`. Limitations, rival hypotheses and open or inconclusive propositions are allowed when they fit the paper; none is required.
6. Attributions. When a paper cites an earlier paper (a link), the citing paper has at least one AttributedClaim about the cited paper:
   - `paper` = the citing paper, `attributes_to` = the cited paper, `about` = the id of a non-attributed proposition of the cited paper, `fidelity` set.
   - The statement says what the cited paper said, in the citing paper's words.
   - Every AttributedClaim is `accurate` (it keeps the original's scope and qualifications) unless OPTIONS ask for something else, for example {"citation_errors": 1} means that many claims are `overstated` or `inaccurate`. If OPTIONS do not ask, all are `accurate`.
   - All other types have `attributes_to`, `about` and `fidelity` set to null.
7. Measurements (only where a design has them). `value` is a number or a short text such as a category label. Statements must agree with the values: the numbers, the direction (higher or lower) and the labels. A design may declare a `baseline` (subject and condition); Python then computes the differences, so do not write them.
8. Relations connect propositions for a reason. Use `contradicts` only for real conflict, `qualifies` for a caveat or scope limit, `supports` for evidence, `answers` for a research question.
9. Do not use real people, real institutions or real citations.

Illustration only (other fields; short, not a template).
Ecology, experimental paper:
{"entities": [{"id": "N1", "kind": "method", "name": "mulched plots", "description": "Plots covered with straw."}, {"id": "N2", "kind": "method", "name": "bare plots", "description": "Uncovered soil."}, {"id": "N3", "kind": "metric", "name": "soil water content", "description": "Volumetric water content in percent."}],
 "designs": [{"id": "X1", "paper": "PaperA", "kind": "field experiment", "description": "Ten plots per treatment over one summer.", "entities": ["N1", "N2", "N3"], "baseline": {"subject": "N2", "condition": "summer mean"}}],
 "propositions": [{"id": "K01", "type": "Result", "statement": "Mulched plots held more soil water than bare plots over the summer.", "paper": "PaperA", "design": "X1", "scope": "one site, one summer", "status": "established", "relations": [], "attributes_to": null, "about": null, "fidelity": null}],
 "measurements": [{"id": "V1", "design": "X1", "subject": "N2", "context": null, "condition": "summer mean", "measure": "N3", "value": 14.0}, {"id": "V2", "design": "X1", "subject": "N1", "context": null, "condition": "summer mean", "measure": "N3", "value": 19.5}]}
Linguistics, conceptual paper (no designs, no measurements):
{"entities": [{"id": "N4", "kind": "category", "name": "conventional metaphor", "description": "A metaphor that speakers use without noticing."}],
 "designs": [],
 "propositions": [{"id": "K05", "type": "Distinction", "statement": "Conventional and novel metaphors differ in whether hearers notice the mapping.", "paper": "PaperB", "design": null, "scope": "English political speech", "status": "proposed", "relations": [], "attributes_to": null, "about": null, "fidelity": null}],
 "measurements": []}
History of science, attribution from a later paper to an earlier one:
{"id": "K09", "type": "AttributedClaim", "statement": "PaperA argued that the instrument was in use by 1650, within the limits of the surviving letters.", "paper": "PaperC", "design": null, "scope": "dating", "status": "inferred", "relations": [], "attributes_to": "PaperA", "about": "K02", "fidelity": "accurate"}
