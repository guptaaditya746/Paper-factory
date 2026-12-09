Task: write candidate benchmark questions about a small set of synthetic scientific papers. Write each one as a researcher would who has an information need and does not know which document holds the answer.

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
9. Name the topic, method, phenomenon or claim clearly, and do not name the source document. Do not write "the taxonomy paper", "the comparison study", "the case study", "the first paper", "the later study", "the proposed approach" or similar, unless the question also gives the work's title in quotation marks. A question that compares works, checks a citation or asks what a paper attributes to another (citation_fidelity, attribution) may identify works by title or by a named method; no other question needs to.
10. The question must make sense to a reader who has not seen the papers, and the papers must still be the place that answers it (it cannot be answered from general knowledge).
11. Do not presuppose the answer or a finding that the question has not been told about. If a question is too broad once the source is not named, narrow its scientific scope (a setting, a method, a quantity); do not add the paper's name. Being broad is not the same as being hard.
12. Do not force a question to need several papers. One paper is enough when the content supports it.

Poor to better, on a made-up topic (do not reuse the wording or the topic):
- Poor: "Why does the first paper say the compost heaps cooled early?" Better: "Why do compost heaps with a high carbon-to-nitrogen ratio cool earlier than balanced heaps, and what limit does the evidence have?" (names the phenomenon, not the paper, and does not assume the cause)
- Poor: "What does the later study add to the earlier trial's finding?" Better: "Does mixing wood chips into small compost heaps change how long they stay above 55 degrees, and does that hold when the heaps are turned weekly?" (a researcher's question with a narrowed scope)
- Poor: "What do the papers say about compost?" Better: "Which turning schedule kept small compost heaps above 55 degrees for longest, and over what range of heap sizes was this observed?" (too broad, so narrowed by setting and quantity instead of by naming a paper)
- Allowed: "Does the 'Heat Loss in Small Heaps' report describe the earlier aeration trial's temperature result fairly?" (a citation question, works named by title)

Illustrations only (other fields; do not reuse their wording or topics):
- {"category":"conceptual","question":"How does the survey separate pioneer species from ruderal species, and what trait decides the split?","targets":["PaperA:K02"]}
- {"category":"citation_fidelity","question":"Does the later report describe the original excavation's dating of the settlement fairly?","targets":["PaperB:K11"]}
- {"category":"synthesis","question":"Given how the field survey defines a disturbed plot, does the later trial's result on regrowth speed apply to the plots the survey studied?","targets":["PaperA:K03","PaperB:K14"]}
