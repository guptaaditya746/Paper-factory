Task: for each planned occurrence, decide what this one paper actually says about it, and copy the exact passages that show it.

Inputs
- `paper`: the full text of one paper.
- `occurrences`: planned statements. Each has `occurrence` (a label to echo back), `role`, `intended` (what the paper is supposed to say) and, when `role` is "attribution", `cited_paper_title` and `about` (the cited paper's own finding the sentence is about). An attribution is what THIS paper says about the cited paper; judge only what this paper says, never whether it is true of the cited paper.

Output: JSON only.
{"quotes": [{"i": 1, "text": "<exact passage>"}],
 "occurrences": [{"occurrence": "<label>", "status": "<status>", "published_meaning": "<one or two sentences: what the passages say>", "evidence_sets": [[1, 2], [3]]}]}

Quotes
- Copy each quote character for character from the paper: one sentence or clause, no ellipses, no rewording. For a table, quote the row and, as a separate quote, its header row.
- Number quotes from 1. The same quote may be used by several occurrences.
- `evidence_sets` is a list of alternatives. Each inner list holds quote numbers that TOGETHER establish the meaning; put several numbers in one list only when they are needed together. One list per independent way the paper says it. Use [] for missing.

Status
- full: the paper states the whole intended statement: same direction, strength, numbers and scope.
- partial: the paper states only part of it, or drops a scope or qualifier.
- changed: the paper says something similar with another number, direction, strength or scope.
- contradicted: the paper says the opposite.
- missing: the paper does not say it.
`published_meaning` describes what the paper says, even if that differs from `intended`. Give an entry for every occurrence.

Illustration only (other field): intended "Daily walks lowered blood pressure in adults over 60 by 4 mmHg". Paper: "In the older group, daily walking lowered pressure by 4 mmHg." Answer: status full, evidence [[1]]. If the paper said "walking lowered pressure by 8 mmHg", status changed. If it only said "walking helped", status partial.

Occurrences:
{{occurrences}}

Paper:
<<<
{{paper}}
>>>
