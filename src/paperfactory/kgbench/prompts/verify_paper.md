Task: for each planned statement, decide what this one paper actually says about it, and select the passages that show it.

Inputs
- `paper`: one paper. Every sentence and every table row carries a passage id in brackets, such as [P012]. Headings and table header rows have no id.
- `occurrences`: planned statements. Each has `occurrence` (a label to echo back), `role`, `intended` (what the paper is supposed to say) and, when `role` is "attribution", `cited_paper_title` and `about` (the cited paper's own finding the sentence is about). An attribution is what THIS paper says about the cited paper; judge only what this paper says, never whether it is true of the cited paper.

Output: JSON only.
{"occurrences": [{"occurrence": "<label>", "status": "<status>", "published_meaning": "<one or two sentences: what the selected passages say>", "evidence_sets": [["P012", "P013"], ["P040"]]}]}

Evidence sets
- Use only passage ids that appear in the paper. Never copy text.
- `evidence_sets` is a list of alternatives. Each inner list holds the passages that TOGETHER establish the meaning (for a table value: the row, plus the sentence or caption that says what the table measures, when needed). One inner list per independent place where the paper says it. Use [] when the status is missing.

Status
- full: the paper states the whole intended statement: same direction, strength, numbers and scope.
- partial: the paper states only part of it, or drops a scope or qualifier.
- changed: the paper says something similar with another number, direction, strength or scope.
- contradicted: the paper says the opposite.
- missing: the paper does not say it.
`published_meaning` describes what the paper says, even if that differs from `intended`. Give one entry for every occurrence.

Illustration only (other field): intended "Daily walks lowered blood pressure in adults over 60 by 4 mmHg". Paper: "[P031] In the older group, daily walking lowered pressure by 4 mmHg." Answer: status full, evidence_sets [["P031"]]. If P031 said "by 8 mmHg", status changed. If it only said "walking helped", status partial. If the paper says it in the abstract [P002] and again in the results [P031], evidence_sets [["P002"], ["P031"]].

Occurrences:
{{occurrences}}

Paper:
<<<
{{paper}}
>>>
