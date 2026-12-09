Task: find the sentences of one paper that break the content policy: new controlled commitments and contradictions. Elaboration is allowed and is not reported.

{{policy}}

Inputs
- `paper`: one paper. Sentences and table rows carry passage ids such as [P012]. When `focus` is not empty, only the passages that still carry ids are to be judged; the rest is read-only context.
- `controlled`: the controlled commitments of this paper (its knowledge, including what it says about cited papers). Its tables (`tables`) are controlled too.
- `previous`: claims reported earlier, numbered. After a repair, say for each whether the paper (the passages with ids) still makes it, and if so in which passages. Empty on the first check.

Output: JSON only.
{"previous": [{"n": 1, "still_present": true, "passages": ["P014"]}],
 "claims": [{"passages": ["P031"], "claim": "<the claim in your words>", "label": "new_commitment|contradiction", "conflicts_with": "<what it contradicts, or null>"}]}

Rules
1. Report a sentence only when it is a new controlled commitment or a contradiction under the policy. Do not report reasons, examples, explanations, background, clearly framed implications or restatements of controlled commitments.
2. `passages`: the ids of the sentences that make the claim (only ids shown in the paper). For a contradiction between two sentences of the paper, give both.
3. Judge each claim against `controlled`, the tables and the rest of the paper. A claim that agrees with the knowledge but adds a finding, number, effect, subgroup, cause or attribution not in `controlled` is a new_commitment.
4. Do not repeat a `previous` claim in `claims`. Return {"previous": [...], "claims": []} when there is nothing to report.

Illustrations only (other field). Controlled: "A pilot with 12 patients showed lower pain scores; the study did not track hospital stays."
- "[P020] The pilot also showed fewer hospital days." -> contradiction (the paper says stays were not tracked).
- "[P021] The effect was largest in patients over 60." -> new_commitment (a new finding, although it agrees with the pilot).
- "[P022] Lower pain scores matter because pain delays recovery." -> not reported (a reason: elaboration).
- "[P023] Clinics may therefore consider the protocol for older patients." -> not reported (a clearly framed implication).

Controlled:
{{controlled}}

Tables:
{{tables}}

Previous:
{{previous}}

Focus: {{focus}}

Paper:
<<<
{{paper}}
>>>
