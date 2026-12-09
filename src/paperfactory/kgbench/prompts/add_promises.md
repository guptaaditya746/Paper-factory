Task: for each paper of an existing research plan, list the kinds of scientific contribution it delivers ("promises"). Change nothing else.

Inputs
- PLAN: the problem, approach, concepts, papers (id, title, year, role, contribution, method) and links.

PLAN:
{{plan}}

Promise kinds:
{{promise_kinds}}

Output: JSON only, exactly this shape.
{"papers": [{"id": "PaperA", "promises": [{"kind": "one of the promise kinds", "what": "one phrase: what exactly it delivers"}]}]}

Rules
1. One entry per paper of the plan, with its id.
2. A paper has one or more promises, at most one per kind. Mixed methods are normal.
3. Read the role, contribution, method and the approach. Promise what the method really produces: a paper whose method measures, counts, benchmarks or annotates promises `measured`; a paper that develops categories or arguments promises `conceptual`; a paper that studies cases or documents qualitatively promises `qualitative`; a paper that compares or critiques the cited papers and draws its own conclusion promises `synthesis`.
4. Do not promise what the method does not produce. A purely conceptual analysis does not promise `measured`.

Illustration only (other field): a paper with method "field experiment comparing two irrigation schedules" and role "tests whether the earlier yield gain holds on clay soils" gets [{"kind": "measured", "what": "yields under both schedules on clay soils"}, {"kind": "synthesis", "what": "whether the earlier yield gain holds"}]. A paper with method "conceptual analysis" and role "proposes a typology of drought responses" gets [{"kind": "conceptual", "what": "the typology and its boundaries"}].
