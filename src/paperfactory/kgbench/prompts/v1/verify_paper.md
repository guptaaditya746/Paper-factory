Task: for each planned proposition, decide whether the paper below states it, and copy the exact sentences that show it.

Paper id: {{pid}}

Paper text:
<<<
{{paper}}
>>>

Planned propositions (each has `id`, `type`, `statement`, `scope`). The `statement` is what this paper is supposed to say, even if it is a cautious, loose or one-sided description of another paper:
{{propositions}}

Output: JSON only, exactly this shape:
{"judgements": [{"id": "<proposition id>", "status": "<status>", "note": "<one short reason>", "evidence_sets": [["<quote>", "<quote>"], ["<quote>"]]}]}

One judgement for every proposition id, in the same order.

Status values:
- full: the paper states the whole proposition, with the same numbers, direction and scope.
- partial: the paper states only a part of it, or leaves out the scope or a qualifier.
- missing: the paper does not say it anywhere.
- changed: the paper says something similar but with a different number, direction, strength or scope than the statement.
- contradicted: the paper says the opposite.
- context: the statement is background that the paper only implies; there is no sentence to point at.

Evidence sets:
- `evidence_sets` is a list of alternatives. Each inner list is a set of quotes that together are enough to show the proposition. Use one inner list per independent way the paper shows it. Use several quotes in one inner list only when they are needed together.
- Every quote must be copied character for character from the paper text: one sentence or clause, no ellipses, no rewording, no added words.
- For a table, quote the full table row and also quote its header row, as two separate quotes in the same inner list.
- The same sentence may be quoted for several propositions.
- For status full, partial, changed or contradicted, give at least one quote. For missing or context, use "evidence_sets": [].

Illustration (any field, not from this paper):
Proposition: {"id": "K9", "type": "Observation", "statement": "Larger batches lowered accuracy by 2 points."}
Paper sentence: "Increasing the batch size cost us 2 points of accuracy."
Answer: {"id": "K9", "status": "full", "note": "same size and direction", "evidence_sets": [["Increasing the batch size cost us 2 points of accuracy."]]}
