Task: for each item, compare an answer with a list of required propositions and say which ones the answer covers.

Inputs
- ITEMS: a list; each item has an `id` and:
  - `question`.
  - `gold`: `required_propositions` (each `id`, `meaning`) and `verdict` (`supported`, `contradicted`, `insufficient_support` or null).
  - `answer`: `answer` text and `verdict` given by whoever answered (may be null).

ITEMS
{{items}}

Output: one JSON object, no other text:
{"results": [{"id": str, "coverage": [{"id": str, "covered": "yes" | "partly" | "no"}],
 "verdict_agreement": "agree" | "disagree" | "not_applicable",
 "contradicts_gold": bool}]}

Rules
1. One result per item id. Judge each item on its own; items have nothing to do with each other.
2. One `coverage` entry per required proposition of that item, with its id. `yes`: the answer states it, in any wording. `partly`: the answer states only a part of it or states it with a different condition. `no`: the answer does not state it.
3. `verdict_agreement`: if the item's gold verdict is null, `not_applicable`. Otherwise compare the answer's verdict (or, if it gave none, the conclusion of its text) with the gold verdict: `agree` or `disagree`.
4. `contradicts_gold` is true only if the answer asserts something that is incompatible with a required proposition. An answer that leaves something out does not contradict it.
5. Judge only what the answer says. Do not reward an answer for what it could have said.

Illustration only (another field):
ITEMS: [{"id":"Q1","question":"What did cold storage do to spores?","gold":{"required_propositions":[{"id":"AP1","meaning":"Cold storage lowers spore counts"},{"id":"AP2","meaning":"The effect vanishes after 6 weeks"}],"verdict":null},"answer":{"answer":"Spore counts fell in cold storage.","verdict":null}}]
Output: {"results":[{"id":"Q1","coverage":[{"id":"AP1","covered":"yes"},{"id":"AP2","covered":"no"}],"verdict_agreement":"not_applicable","contradicts_gold":false}]}
