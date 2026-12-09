Task: write candidate benchmark questions about a small set of synthetic scientific papers, the way a careful researcher who has read them would ask.

Inputs
- PAPERS: the full published text of each paper, under a label such as `=== PaperX ===`. The labels are private.
- POINTS: the scientific points each paper was planned to make. Each has `id`, `paper`, `kind` (what sort of point: Result, Method, Definition, Limitation, ...), `role` ("original" = the paper's own point, "attribution" = the paper describes a point of an earlier paper) and `planned` (the planned wording). For an attribution, `cites_paper` names the cited paper. The PAPERS are what counts: ask about a point only as the published text states it.
- LINKS: which paper cites which, and in what way (`from`, `to`, `kind`).
- OPPORTUNITIES: ideas for questions, written when the papers were planned. Use them only where the PAPERS support them.
- OPTIONS: free wishes from the user; follow them where they apply to questions.
- N: about how many candidates to write.

PAPERS
{{papers}}

POINTS
{{points}}

LINKS
{{links}}

OPPORTUNITIES
{{opportunities}}

OPTIONS
{{options}}

N: {{n}}

Output: one JSON object, no other text:
{"candidates": [{"category": str, "question": str, "targets": [point ids]}]}

Categories (a menu, not a quota; use only what the content supports, and none of them is required):
- explanation: why or how something is the case, or what a paper's reasoning is.
- synthesis: needs points from two or more papers combined.
- claim_verification: does a stated claim hold, according to the papers.
- citation_fidelity: does a citing paper describe a cited paper's point fairly. Targets contain exactly one attribution point.
- methodology: how a study, analysis or scheme was set up, and why.
- conceptual: what a definition, distinction or category means, and how concepts relate.
- scope_limitations: where a point holds, where it stops, what was left out.
- contradiction_uncertainty: papers or points that disagree, or are left open.
- factual: one specific thing a paper states (a name, a value, a decision).

Rules
1. `targets` are ids from POINTS: all the points a reader needs in order to answer, and no others.
2. A reader who has the papers can answer the question from the published text. A reader who has not read them cannot guess it from the wording.
3. Never write an id (point ids, `K..`, `P..`) or a paper label in a question. Refer to papers by what they did ("the comparison study", "the paper that proposes the taxonomy").
4. The question does not contain its own answer and does not copy a sentence from the papers.
5. Let the content decide the mix. If the papers have no numbers, write no numerical questions. If they have no disagreement, write no contradiction questions. Do not invent a limitation, an error or a conflict.
6. Each question differs from the others in topic or angle.
7. Prefer questions that need understanding: why or how, what a distinction implies, how a method supports a conclusion, where a result stops holding, how two papers relate. Plain factual lookups (one name or value) are at most one in five.
8. Write about N candidates, fewer if the content does not support that many different questions.

Illustrations only (other fields; do not reuse their wording or topics):
- {"category":"conceptual","question":"How does the survey separate pioneer species from ruderal species, and what trait decides the split?","targets":["PaperA:K02"]}
- {"category":"citation_fidelity","question":"Does the later report describe the original excavation's dating of the settlement fairly?","targets":["PaperB:K11"]}
- {"category":"synthesis","question":"Given how the field survey defines a disturbed plot, does the later trial's result on regrowth speed apply to the plots the survey studied?","targets":["PaperA:K03","PaperB:K14"]}
