Task: list study-specific empirical claims in the paper that the plan does not cover.

Paper id: {{pid}}

Paper text:
<<<
{{paper}}
>>>

Planned propositions (the paper is allowed to state these):
{{propositions}}

Planned result tables (numbers in these are allowed):
{{tables}}

Output: JSON only, exactly this shape:
{"unplanned": [{"quote": "<exact sentence>", "claim": "<the claim in your own words>", "severity": "material|minor"}]}
Return {"unplanned": []} when there are none.

What counts:
- A new finding, a new number, a new comparison, or a causal explanation of this study's own results that no planned proposition or table states.
- material: a reader could be misled about what the study found, or could cite it as a result. minor: a harmless detail or wording.
What does not count: claims already covered by a planned proposition, numbers in the planned tables, general background knowledge, descriptions of method steps, the reference list.

Rules:
- Each quote is copied character for character from the paper: one sentence or clause, no ellipses.
- Do not repeat the same claim twice.

Illustration (any field):
Planned: "Method X scored 61 on set S." Paper sentence: "Method X also halved the training time, because it caches intermediate states."
Answer: {"unplanned": [{"quote": "Method X also halved the training time, because it caches intermediate states.", "claim": "X halves training time through caching", "severity": "material"}]}
