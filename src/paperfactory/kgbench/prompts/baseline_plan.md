Task: turn a research idea into a short plan for a small collection of related scientific papers. The papers are synthetic and written for a benchmark.

Inputs
- IDEA: free text describing a research area or question.
- N_PAPERS: how many papers the collection must contain.

IDEA:
{{idea}}

N_PAPERS: {{n_papers}}

What to do
1. Plan exactly N_PAPERS papers, oldest first. Give each a title, a year, and its contribution: what the paper does (proposes, compares, measures, argues, reviews) and how (experiment, annotation study, conceptual analysis, case study, survey...). Choose the kind of research that fits the idea. Every paper's contribution must differ from the others.
2. Say how the papers cite each other. A citation means "the paper `from` cites the earlier paper `to`" and says in one sentence how it builds on, tests, refines or disputes it (`how`), and names the kind of relationship (`kind`, one of: {{kinds}}). Every paper must be connected to the others (ignoring direction). A paper may cite only papers that come before it and have the same or an earlier year. Years never decrease from one paper to the next.

Output: JSON only, exactly this shape.
{"papers": [{"id": "PaperA", "title": "string", "year": 2019, "contribution": "string"}],
 "cites": [{"from": "PaperB", "to": "PaperA", "kind": "one of the kinds", "how": "string"}]}

Rules
- Paper ids look like PaperA, PaperB, ... in order of year.
- Titles are plain titles, without a "Working title" prefix.

Illustration only (other topic, two papers):
{"papers": [{"id": "PaperA", "title": "Do Street Trees Cool Neighbourhoods?", "year": 2018, "contribution": "Measures summer surface temperatures on 12 streets with and without trees in a field study."},
            {"id": "PaperB", "title": "Why Tree Cooling Differs Between Cities", "year": 2021, "contribution": "Argues from a conceptual analysis that soil moisture explains the differences between earlier tree-cooling studies."}],
 "cites": [{"from": "PaperB", "to": "PaperA", "kind": "extends", "how": "Takes the field measurements of Do Street Trees Cool Neighbourhoods? as one case that its explanation must account for."}]}
