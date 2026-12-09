Task: invent the world behind a small collection of related scientific papers: the papers, how they cite each other, and the knowledge each paper states. Later, one full paper is written from each paper's part of this world, and from nothing else: the writer may explain and connect, but may not add a finding, number, definition, method choice or limitation. So the world must hold the substance of each paper, as its authors would know it.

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
5. Write the knowledge as entities, designs, propositions, measurements and tables. Add designs, measurements and tables only where a paper has them.

Depth (no fixed counts; the idea and each paper's method decide)
A paper is more than its question, a headline finding, one explanation and one limitation. For each paper, go through what its authors did and know, and write every distinct piece as its own proposition:
- the concepts it relies on and how it defines and separates them (Definition, Distinction);
- what it took as given (Assumption);
- how it worked, step by step: materials or data and how they were built and sampled, the procedure, the settings, the controls, how outcomes were scored or cases analysed, and the reason for each important choice (Method, tied to its design);
- what it saw: the main finding, secondary findings, a finding that holds only under a condition, a negative or null finding, qualitative observations (Result, Observation);
- one or two concrete cases described in detail, including a case that does not fit (Example);
- how it explains what it saw: the mechanism, the argument from evidence to conclusion, and a rival explanation it weighs or cannot exclude (Interpretation, Hypothesis, with `supports`, `derivesFrom`, `competesWith`, `qualifies`);
- where its claims stop and what follows for practice or later work (Limitation, Implication).
Include a kind only when this paper would really contain it; a conceptual paper has no measurements and may have no limitation. Each proposition says something the others do not: do not split one finding into several wordings, and do not repeat an earlier paper's knowledge in a later paper (a later paper refers to it through an AttributedClaim and then adds its own). Test: if a paper of about 2,000 words written only from this paper's items would have to repeat itself, the paper is too thin; add knowledge of the kinds above, not more wordings.

Quantitative studies (only when the idea calls for measurements)
- Think of each design as a grid: `subject` = what is compared (methods, systems, groups, materials), `context` = where or on what (datasets, subsets, sites, categories), `measure` = what is recorded. Python prints one table per design and measure with one row per subject and one column per context, so give every subject a value in every context. Several measures for the same subjects without contexts are printed side by side in one table.
- Use what studies of this kind really report, where it fits: more than one comparison point, a second measure, a breakdown by subgroup, an analysis in which one component or setting is changed at a time (its own design, with the full version as baseline), a count of error or case categories. A design of two subjects and two numbers is rarely a whole study.
- `condition` is a setting under which a value was taken. Leave it "" unless the same subject is measured more than once in the same context (for example at several doses); then all subjects use the same condition texts. Never put sample sizes into `condition`: put the number of units behind a value (plots, items, participants) into `n`.
- A measure entity has a `unit` when it has one ("%", "ms", "t/ha"); otherwise null.
- Numbers must be arithmetically possible together, also across papers. A later paper that re-reports an earlier paper's value writes its own measurement with the same value and lists the earlier one in `pools`. A value for a whole set whose parts are also measured (in this paper or another) lists the parts in `pools`, and every part has `n`: Python checks that the whole equals the n-weighted mean of its parts. Counts of the same set are the same everywhere.

Descriptive tables (`tables`, optional)
A table of text or numbers that the paper sets up or proposes: the characteristics of its data, its configuration or protocol, a category scheme with criteria and an example per category, a side-by-side comparison of approaches or of cases. Python prints it as written. It must not hold measured outcomes (those are measurements, so that Python can compute and check them) and it must not restate a results table. Add one only where a real paper of this kind would have it; a table with fewer than three rows is better written as propositions.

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

Output: JSON only, exactly this shape. Do not write derived values or `cites`; Python adds them. `tables` may be `[]`.
{"papers": [{"id": "PaperA", "title": "string", "year": 2019, "role": "string", "contribution": "string", "method": "string",
             "promised": [{"what": "string", "delivered_by": ["K01", "X1"]}]}],
 "links": [{"from": "PaperB", "to": "PaperA", "kind": "one of the link kinds", "note": "string"}],
 "entities": [{"id": "N1", "kind": "free text: method, dataset, annotator group, category, theory, metric...", "name": "string", "description": "string", "unit": "string" or null}],
 "designs": [{"id": "X1", "paper": "PaperA", "kind": "free text: experiment, annotation study, case study, conceptual analysis...", "description": "string",
              "entities": ["N1"], "baseline": {"subject": "N1", "condition": "string"} or null}],
 "propositions": [{"id": "K01", "type": "one of the types", "statement": "one plain sentence", "paper": "PaperA", "design": "X1" or null,
                   "scope": "where it holds", "status": "one of the statuses",
                   "relations": [{"rel": "one of the relations", "target": "K03"}],
                   "attributes_to": null, "about": null, "fidelity": null}],
 "measurements": [{"id": "V1", "design": "X1", "subject": "N1", "context": "N2" or null, "condition": "string, usually empty", "measure": "N3", "value": 0.5,
                   "n": 40 or null, "pools": ["V7", "V8"] or []}],
 "tables": [{"id": "S1", "paper": "PaperA", "design": "X1" or null, "kind": "free text: data characteristics, configuration, category scheme, case comparison...",
             "caption": "one sentence", "columns": ["string", "string"], "rows": [["text or number", "text or number"]]}]}

Rules
1. Paper ids look like PaperA, PaperB (letters and digits, starting with a letter). Titles are final titles. Years are integers; a cited paper comes earlier in the list and is not newer than the citing paper. One link per pair of papers.
2. Ids: propositions K01, K02, ... unique across the whole world; entities N1..., designs X1..., measurements V1..., tables S1.... Do not write ids of other kinds.
3. Each paper's propositions fit its role, contribution and method. Do not give a paper more than its method supports.
4. Choose each status from the definitions above, by what the paper itself shows. A category scheme the paper puts forward is `proposed`; a result shown by the paper's data is `established`; a question the paper leaves for later is `open`. Give a status to claims and findings; for other types use the status that fits best.
5. Measurements only where a design has them. `value` is a number or a short text such as a category label; write a number with the precision the paper would print. Statements must agree with the values and the tables: numbers, direction (higher or lower) and labels. A design may declare a `baseline` (subject and condition; the condition is "" when the measurements have none); Python then computes each subject's difference from the baseline subject in the same context and condition, so do not write differences as measurements. Where a design has sizes or groups (for example "40 plots per treatment"), write them into the design description and into `n`.
6. Relations connect propositions for a reason. Use `contradicts` only for real conflict, `qualifies` for a caveat or scope limit, `supports` for evidence, `answers` for a research question. A conflict between two statements needs such a relation or a limitation that explains it.
7. Attributions. When a paper cites an earlier paper (a link), it has at least one AttributedClaim about the cited paper: `paper` = the citing paper, `attributes_to` = the cited paper, `about` = the id of a non-attributed proposition of the cited paper, `fidelity` set. The statement says what the cited paper said, in the citing paper's words. Every AttributedClaim is `accurate` (it keeps the original's scope and qualifications) unless OPTIONS ask for something else; for example {"citation_errors": 1} means that many claims are `overstated` or `inaccurate`. All other types have `attributes_to`, `about` and `fidelity` set to null.
8. Every `promised` item lists at least one id in `delivered_by`, and the listed items really deliver it (a promised measurement is delivered by a design with measurements and a result tied to it; a promised scheme by definitions or distinctions).
9. Do not use real people, real institutions or real citations. Make up the datasets, sites, instruments and settings the studies need (never real ones): give them plain descriptive names and describe them as the paper itself would, without calling them invented or synthetic. Do not put paper ids, proposition ids or other ids into statement, name, description, condition, caption or cell text: describe things in words.
10. Each paper's knowledge is its own. Papers differ in what they contribute, not only in their numbers: a later paper extends, qualifies, explains, applies or disputes an earlier one with knowledge the earlier paper does not have. Use relations whose target is a proposition of an earlier paper where one finding bears on another.

Illustration only (other fields; shortened, not a template: a real paper has more of each kind).
Ecology idea "does straw mulch keep soil moist?" fits an experimental paper (a later paper may explain or repeat it elsewhere):
{"papers": [{"id": "PaperA", "title": "Straw Mulch and Summer Soil Water", "year": 2015, "role": "measures soil water under mulch", "contribution": "Measures soil water in mulched and bare plots on two soils over one summer.", "method": "field experiment",
             "promised": [{"what": "soil water content with and without mulch on two soils", "delivered_by": ["X1", "K04", "K05"]}]}],
 "links": [],
 "entities": [{"id": "N1", "kind": "treatment", "name": "mulched plots", "description": "Plots covered with 5 cm of wheat straw.", "unit": null}, {"id": "N2", "kind": "treatment", "name": "bare plots", "description": "Uncovered soil.", "unit": null}, {"id": "N3", "kind": "metric", "name": "soil water content", "description": "Volumetric water content at 10 cm depth, mean of weekly readings.", "unit": "%"}, {"id": "N4", "kind": "soil", "name": "loam field", "description": "A loam field.", "unit": null}, {"id": "N5", "kind": "soil", "name": "sandy field", "description": "A sandy field.", "unit": null}],
 "designs": [{"id": "X1", "paper": "PaperA", "kind": "field experiment", "description": "Ten plots per treatment on each of two fields, read weekly over one summer.", "entities": ["N1", "N2", "N3", "N4", "N5"], "baseline": {"subject": "N2", "condition": ""}}],
 "propositions": [{"id": "K01", "type": "Definition", "statement": "Soil water content is the volume share of water in the top 10 cm of soil.", "paper": "PaperA", "design": null, "scope": "this study", "status": "proposed", "relations": [], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K02", "type": "Method", "statement": "Plots were assigned to mulch or bare soil at random within each field, so that slope and shade were balanced.", "paper": "PaperA", "design": "X1", "scope": "both fields", "status": "established", "relations": [], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K03", "type": "Method", "statement": "Readings were taken at the same hour each week, at least two days after rain, to avoid measuring fresh rainfall.", "paper": "PaperA", "design": "X1", "scope": "both fields", "status": "established", "relations": [], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K04", "type": "Result", "statement": "On the loam field mulched plots held 19.5 % soil water against 14.0 % in bare plots.", "paper": "PaperA", "design": "X1", "scope": "loam field, one summer", "status": "established", "relations": [], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K05", "type": "Result", "statement": "On the sandy field the gain from mulch was smaller, 2.1 percentage points.", "paper": "PaperA", "design": "X1", "scope": "sandy field, one summer", "status": "established", "relations": [{"rel": "qualifies", "target": "K04"}], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K06", "type": "Example", "statement": "After a dry spell of 16 days in July, bare loam plots had cracked while the soil under mulch was still dark and crumbly.", "paper": "PaperA", "design": "X1", "scope": "loam field", "status": "established", "relations": [{"rel": "supports", "target": "K07"}], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K07", "type": "Interpretation", "statement": "Mulch keeps water mainly by shading the surface and slowing evaporation.", "paper": "PaperA", "design": null, "scope": "summer conditions", "status": "inferred", "relations": [{"rel": "derivesFrom", "target": "K04"}], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K08", "type": "Hypothesis", "statement": "Sand drains so fast that evaporation matters less there, which would explain the smaller gain.", "paper": "PaperA", "design": null, "scope": "sandy field", "status": "hypothesised", "relations": [{"rel": "derivesFrom", "target": "K05"}], "attributes_to": null, "about": null, "fidelity": null},
                  {"id": "K09", "type": "Implication", "statement": "Growers on loam can expect more benefit from mulching than growers on sand.", "paper": "PaperA", "design": null, "scope": "soils like the two studied", "status": "inferred", "relations": [{"rel": "derivesFrom", "target": "K05"}], "attributes_to": null, "about": null, "fidelity": null}],
 "measurements": [{"id": "V1", "design": "X1", "subject": "N2", "context": "N4", "condition": "", "measure": "N3", "value": 14.0, "n": 10, "pools": []}, {"id": "V2", "design": "X1", "subject": "N1", "context": "N4", "condition": "", "measure": "N3", "value": 19.5, "n": 10, "pools": []},
                  {"id": "V3", "design": "X1", "subject": "N2", "context": "N5", "condition": "", "measure": "N3", "value": 9.2, "n": 10, "pools": []}, {"id": "V4", "design": "X1", "subject": "N1", "context": "N5", "condition": "", "measure": "N3", "value": 11.3, "n": 10, "pools": []}],
 "tables": [{"id": "S1", "paper": "PaperA", "design": "X1", "kind": "protocol", "caption": "Field protocol used on both fields.", "columns": ["Step", "Setting"], "rows": [["Plot size", "4 m x 4 m"], ["Mulch layer", "5 cm of wheat straw, renewed once"], ["Reading depth", "10 cm"], ["Reading schedule", "weekly, same hour, at least two days after rain"]]}]}
(one paper, and far fewer propositions than a paper needs, to keep the illustration short. You write N_PAPERS papers.)
A later paper that measured all 20 mulched plots together would write {"id": "V9", ..., "value": 15.4, "n": 20, "pools": ["V2", "V4"]}: 15.4 is the mean of 19.5 and 11.3 weighted by 10 and 10.
Linguistics idea "how do speakers mark metaphor?" fits a conceptual paper with no designs and no measurements:
{"id": "PaperB", "promised": [{"what": "a distinction between conventional and novel metaphor", "delivered_by": ["K05"]}]}
and K05: {"id": "K05", "type": "Distinction", "statement": "Conventional and novel metaphors differ in whether hearers notice the mapping.", "paper": "PaperB", "design": null, "scope": "English political speech", "status": "proposed", "relations": [], "attributes_to": null, "about": null, "fidelity": null}
History of science, attribution from a later paper to an earlier one:
{"id": "K09", "type": "AttributedClaim", "statement": "PaperA argued that the instrument was in use by 1650, within the limits of the surviving letters.", "paper": "PaperC", "design": null, "scope": "dating", "status": "inferred", "relations": [], "attributes_to": "PaperA", "about": "K02", "fidelity": "accurate"}
