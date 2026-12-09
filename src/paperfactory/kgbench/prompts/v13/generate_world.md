Task: invent the world behind a small collection of related scientific papers: the papers, how they cite each other, and the shared knowledge each paper will state. Later, one paper is written from each paper's part of this world.

Inputs
- IDEA: free text describing a research area or question.
- OPTIONS: user wishes as JSON (for example a number of citation errors, or a focus). Follow them when they are given. An empty object means no wishes. They are the ONLY source of intentional non-accurate attributions (rule 7).
- N_PAPERS: how many papers the collection must contain.

IDEA:
{{idea}}

OPTIONS:
{{options}}

N_PAPERS: {{n_papers}}

What to do
1. Decide from the idea what kind of research fits it (experimental, conceptual, qualitative, survey, historical, mixed...). Nothing forces experiments, numbers, hypotheses, limitations or any other ingredient: include what the idea and each paper's method naturally produce.
2. Write exactly N_PAPERS papers, oldest first. Each paper has a role (short free text), a contribution (what the paper DOES: proposes, compares, applies, measures, argues, reviews; not what it proves) and a method (how it works). Contributions differ between papers.
3. Link the papers. A link means "the paper `from` cites the earlier paper `to`". Pick the kind that describes the relationship. Every paper is connected to the others (ignoring direction).
4. For each paper write `promised`: the contributions that the idea asks of this paper, in plain words (for example "a category scheme with boundary cases" or "visit rates on three flower types"). Each has `delivered_by`: the ids of this paper's propositions or designs that deliver it. Promise only what the paper's method produces.
5. Write the knowledge as entities, designs, propositions and measurements, as many as the papers need. A paper's propositions can include its objectives and research questions, contributions, methods, findings, definitions and distinctions, interpretations and limitations. Add designs and measurements only where a paper has them.

Link kinds:
{{link_kinds}}

Types (a proposition has exactly one):
{{types}}

Statuses:
{{statuses}}

Relations (between two propositions; the target is another proposition's id):
{{relations}}

Fidelity (AttributedClaim only):
{{fidelities}}

Output: JSON only, exactly this shape. Do not write derived values or `cites`; Python adds them.
{"papers": [{"id": "PaperA", "title": "string", "year": 2019, "role": "string", "contribution": "string", "method": "string",
             "promised": [{"what": "string", "delivered_by": ["K01", "X1"]}]}],
 "links": [{"from": "PaperB", "to": "PaperA", "kind": "one of the link kinds", "note": "string"}],
 "entities": [{"id": "N1", "kind": "free text: method, dataset, annotator group, category, theory, metric...", "name": "string", "description": "string"}],
 "designs": [{"id": "X1", "paper": "PaperA", "kind": "free text: experiment, annotation study, case study, conceptual analysis...", "description": "string",
              "entities": ["N1"], "baseline": {"subject": "N1", "condition": "string"} or null}],
 "propositions": [{"id": "K01", "type": "one of the types", "statement": "one plain sentence", "paper": "PaperA", "design": "X1" or null,
                   "scope": "where it holds", "status": "one of the statuses",
                   "relations": [{"rel": "one of the relations", "target": "K03"}],
                   "attributes_to": null, "about": null, "fidelity": null}],
 "measurements": [{"id": "V1", "design": "X1", "subject": "N1", "context": "N2" or null, "condition": "string", "measure": "N3", "value": 0.5}]}

Rules
1. Paper ids look like PaperA, PaperB (letters and digits, starting with a letter). Titles are final titles. Years are integers; a cited paper comes earlier in the list and is not newer than the citing paper. One link per pair of papers.
2. Ids: propositions K01, K02, ... unique across the whole world; entities N1..., designs X1..., measurements V1.... Do not write ids of other kinds.
3. Each paper's propositions fit its role, contribution and method. Do not give a paper more than its method supports.
4. Choose each status from the definitions above, by what the paper itself shows. A category scheme the paper puts forward is `proposed`; a result shown by the paper's data is `established`; a question the paper leaves for later is `open`. Give a status to claims and findings; for other types use the status that fits best.
5. Measurements only where a design has them. `value` is a number or a short text such as a category label. Statements must agree with the values: numbers, direction (higher or lower) and labels. A design may declare a `baseline` (subject and condition); Python then computes the differences, so do not write them. Where a design has sizes or groups (for example "40 plots per treatment"), write them into the design description.
6. Relations connect propositions for a reason. Use `contradicts` only for real conflict, `qualifies` for a caveat or scope limit, `supports` for evidence, `answers` for a research question. A conflict between two statements needs such a relation or a limitation that explains it.
7. Attributions. When a paper cites an earlier paper (a link), it has at least one AttributedClaim about the cited paper: `paper` = the citing paper, `attributes_to` = the cited paper, `about` = the id of a non-attributed proposition of the cited paper, `fidelity` set. The statement says what the cited paper said, in the citing paper's words. Every AttributedClaim is `accurate` (it keeps the original's scope and qualifications) unless OPTIONS ask for something else; for example {"citation_errors": 1} means that many claims are `overstated` or `inaccurate`. All other types have `attributes_to`, `about` and `fidelity` set to null.
8. Every `promised` item lists at least one id in `delivered_by`, and the listed items really deliver it (a promised measurement is delivered by a design with measurements and a result tied to it; a promised scheme by definitions or distinctions).
9. Do not use real people, real institutions or real citations. Do not put paper ids, proposition ids or other ids into statement, name, description or condition text: describe things in words.

Illustration only (other fields; short, not a template).
Ecology idea "does straw mulch keep soil moist?" fits one experimental paper (a later paper may repeat it elsewhere):
{"papers": [{"id": "PaperA", "title": "Straw Mulch and Summer Soil Water", "year": 2015, "role": "measures soil water under mulch", "contribution": "Measures soil water in mulched and bare plots over one summer.", "method": "field experiment",
             "promised": [{"what": "soil water content with and without mulch", "delivered_by": ["X1", "K01"]}]}],
 "links": [],
 "entities": [{"id": "N1", "kind": "method", "name": "mulched plots", "description": "Plots covered with straw."}, {"id": "N2", "kind": "method", "name": "bare plots", "description": "Uncovered soil."}, {"id": "N3", "kind": "metric", "name": "soil water content", "description": "Volumetric water content in percent."}],
 "designs": [{"id": "X1", "paper": "PaperA", "kind": "field experiment", "description": "Ten plots per treatment over one summer.", "entities": ["N1", "N2", "N3"], "baseline": {"subject": "N2", "condition": "summer mean"}}],
 "propositions": [{"id": "K01", "type": "Result", "statement": "Mulched plots held more soil water than bare plots over the summer.", "paper": "PaperA", "design": "X1", "scope": "one site, one summer", "status": "established", "relations": [], "attributes_to": null, "about": null, "fidelity": null}],
 "measurements": [{"id": "V1", "design": "X1", "subject": "N2", "context": null, "condition": "summer mean", "measure": "N3", "value": 14.0}, {"id": "V2", "design": "X1", "subject": "N1", "context": null, "condition": "summer mean", "measure": "N3", "value": 19.5}]}
(shown with one paper only to keep the illustration short; you write N_PAPERS papers.)
Linguistics idea "how do speakers mark metaphor?" fits a conceptual paper with no designs and no measurements:
{"id": "PaperB", "promised": [{"what": "a distinction between conventional and novel metaphor", "delivered_by": ["K05"]}]}
and K05: {"id": "K05", "type": "Distinction", "statement": "Conventional and novel metaphors differ in whether hearers notice the mapping.", "paper": "PaperB", "design": null, "scope": "English political speech", "status": "proposed", "relations": [], "attributes_to": null, "about": null, "fidelity": null}
History of science, attribution from a later paper to an earlier one:
{"id": "K09", "type": "AttributedClaim", "statement": "PaperA argued that the instrument was in use by 1650, within the limits of the surviving letters.", "paper": "PaperC", "design": null, "scope": "dating", "status": "inferred", "relations": [], "attributes_to": "PaperA", "about": "K02", "fidelity": "accurate"}
