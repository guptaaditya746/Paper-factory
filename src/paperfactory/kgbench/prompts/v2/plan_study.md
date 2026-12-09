Task: turn a research idea into a plan for a small collection of related scientific papers.

Inputs
- IDEA: free text describing a research area or question.
- OPTIONS: user wishes as JSON (for example a number of citation errors, or a focus). Follow them when they are given. An empty object means no wishes.
- N_PAPERS: how many papers the collection must contain.

IDEA:
{{idea}}

OPTIONS:
{{options}}

N_PAPERS: {{n_papers}}

What to do
1. Decide from the idea what kind of research fits it (experimental, conceptual, qualitative, survey, historical, mixed...) and say why in "approach". Conceptual and qualitative studies need no experiments, designs or measurements.
2. Name the shared research problem and its key concepts.
3. Plan exactly N_PAPERS papers, oldest first. Derive each paper's role from the idea. A role is short free text, for example "proposes the first taxonomy" or "re-examines the dating with new archives". There is no required set of roles.
4. For each paper give the contribution and the method.
   - contribution = what the paper DOES (proposes, compares, applies, measures, argues, reviews). Do not say what it proves or finds out.
   - method = how the paper works (experiment, annotation study, conceptual analysis, case study, survey, archival reading...).
   - Every paper's contribution must differ from the others.
5. Link the papers. A link means "the paper `from` cites the earlier paper `to`". Choose the kind that describes the relationship. Link kinds:
{{link_kinds}}
   Every paper must be connected to the others (ignoring direction).
6. List question opportunities: things a careful reader could be asked that need one or several of the papers.

Output: JSON only, exactly this shape.
{"problem": "string",
 "approach": "string",
 "concepts": ["string"],
 "papers": [{"id": "PaperA", "title": "string", "year": 2019, "role": "string", "contribution": "string", "method": "string"}],
 "links": [{"from": "PaperB", "to": "PaperA", "kind": "one of the link kinds", "note": "string"}],
 "question_opportunities": ["string"]}

Illustration only (other fields; short):
- Idea "how do bees choose flowers when nectar is scarce?" fits experimental work. PaperA (2015, role "measures visit rates on three flower types", method "field experiment") and PaperB (2018, role "repeats the study in a drier region", method "field experiment", link kind "replicates").
- Idea "what kinds of metaphor appear in climate speeches?" fits conceptual and qualitative work. PaperA (2016, role "proposes a category scheme for metaphors", method "conceptual analysis") and PaperB (2020, role "applies the scheme to 200 speeches", method "annotation study", link kind "applies").

Rules
- Years are integers. Papers are listed oldest first. A cited paper comes earlier in the list and is not newer than the citing paper.
- Ids look like PaperA, PaperB (letters and digits, starting with a letter).
- Use only the link kinds listed above. No duplicate pairs.
- Do not invent real authors, real citations or real institutions.
- Options are user wishes. Keep them in mind; do not copy them into the plan unless they affect it.
