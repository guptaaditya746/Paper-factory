Task: list the claims in one paper that its plan does not cover, and say how much each one matters.

Inputs
- `paper`: the full text of one paper.
- `planned`: the statements this paper is planned to make (including what it says about cited papers).
- `tables`: the planned result tables (their numbers are planned).

Output: JSON only.
{"unplanned": [{"quote": "<exact sentence from the paper>", "claim": "<the claim in your words>", "severity": "conflict|addition|minor"}]}

Severity
- conflict: the claim contradicts a planned statement, contradicts another sentence of the same paper, or asserts something the paper elsewhere says it did not examine or measure.
- addition: the claim is consistent with the plan but a reader would take it as new knowledge: an extra finding, a new number, a conclusion stronger or wider than planned, or something attributed to a cited paper that no planned statement says about it.
- minor: reasons, examples, restatements, background, framing and transitions that are consistent with the plan and add no new finding. Explaining why a planned rule or definition makes sense is minor.

Rules
- Only list conflict and addition items, plus minor items you are unsure about. Do not list ordinary background.
- Copy each quote character for character from the paper. One entry per claim. Return {"unplanned": []} when nothing is unplanned.

Illustrations only (other field). Planned: "A pilot with 12 patients showed lower pain scores; the study did not track hospital stays."
- "The pilot also showed fewer hospital days." -> conflict (the paper says stays were not tracked).
- "The effect was largest in patients over 60." -> addition (a new finding).
- "Lower pain scores matter because pain delays recovery." -> minor (a reason, consistent with the plan).

Planned:
{{planned}}

Tables:
{{tables}}

Paper:
<<<
{{paper}}
>>>
