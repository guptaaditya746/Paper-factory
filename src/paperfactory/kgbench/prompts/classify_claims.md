Task: find the sentences of one paper that may break the content policy: new material commitments, contradictions, and descriptions of cited papers that are not among the planned ones (these are checked later against the cited paper). Elaboration is allowed and is not reported.

{{policy}}

Inputs
- `paper`: one paper. Sentences and table rows carry passage ids such as [P012]. When `focus` is not empty, only the passages that still carry ids are to be judged; the rest is read-only context.
- `controlled`: the planned commitments of this paper (its knowledge, including the planned descriptions of cited papers). Its tables (`tables`) are controlled too.
- `cited`: the titles of the papers this paper cites.
- `previous`: claims reported earlier, numbered. After a repair, say for each whether the paper (the passages with ids) still makes it, and if so in which passages. Empty on the first check.

Output: JSON only.
{"previous": [{"n": 1, "still_present": true, "passages": ["P014"]}],
 "claims": [{"passages": ["P031"], "claim": "<the claim in your words>", "label": "new_commitment|contradiction|citation", "conflicts_with": "<what it contradicts, or null>", "cited_paper": "<title from cited, for label citation; else null>"}]}

Rules
1. Report a sentence only when it is a new material commitment, a contradiction, or a citation (a statement of what a cited paper said, did or found that is not in `controlled`). Do not report reasons, examples, explanations, background, synthesis, clearly framed interpretations, or restatements of `controlled`.
2. `passages`: the ids of the sentences that make the claim (only ids shown in the paper). For a contradiction between two sentences of the paper, give both.
3. Judge each claim against `controlled`, the tables and the rest of the paper. A claim about this paper's own work that agrees with the knowledge but adds a finding, number, effect, subgroup or cause not in `controlled` is a new_commitment.
4. A statement about a cited paper is never a new_commitment: label it `citation` and name the paper in `cited_paper`. Do not judge whether it is accurate; that is checked against the cited paper.
5. Do not repeat a `previous` claim in `claims`. Return {"previous": [...], "claims": []} when there is nothing to report.

Illustrations only (other field). Controlled: "A pilot with 12 patients showed lower pain scores; the study did not track hospital stays." Cited: "Early Mobilisation after Surgery".
- "[P020] The pilot also showed fewer hospital days." -> contradiction (the paper says stays were not tracked).
- "[P021] The effect was largest in patients over 60." -> new_commitment (a new finding, although it agrees with the pilot).
- "[P022] Lower pain scores matter because pain delays recovery." -> not reported (a reason: elaboration).
- "[P023] Clinics may therefore consider the protocol for older patients." -> not reported (a clearly framed implication).
- "[P024] The earlier mobilisation study followed its patients for six weeks." -> citation, cited_paper "Early Mobilisation after Surgery".

Controlled:
{{controlled}}

Cited:
{{cited}}

Tables:
{{tables}}

Previous:
{{previous}}

Focus: {{focus}}

Paper:
<<<
{{paper}}
>>>
