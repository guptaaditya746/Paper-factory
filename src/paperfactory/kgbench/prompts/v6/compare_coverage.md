Task: compare an answer with a list of required propositions and say which ones the answer covers.

Inputs
- QUESTION.
- GOLD: `required_propositions` (each `id`, `meaning`) and `verdict` (`supported`, `contradicted`, `insufficient_support` or null).
- ANSWER: `answer` text and `verdict` given by whoever answered (may be null).

QUESTION
{{question}}

GOLD
{{gold}}

ANSWER
{{answer}}

Output: one JSON object, no other text:
{"coverage": [{"id": str, "covered": "yes" | "partly" | "no"}],
 "verdict_agreement": "agree" | "disagree" | "not_applicable",
 "contradicts_gold": bool}

Rules
1. One `coverage` entry per required proposition, with its id. `yes`: the answer states it, in any wording. `partly`: the answer states only a part of it or states it with a different condition. `no`: the answer does not state it.
2. `verdict_agreement`: if GOLD verdict is null, `not_applicable`. Otherwise compare the answer's verdict (or, if it gave none, the conclusion of its text) with the GOLD verdict: `agree` or `disagree`.
3. `contradicts_gold` is true only if the answer asserts something that is incompatible with a required proposition. An answer that leaves something out does not contradict it.
4. Judge only what the answer says. Do not reward an answer for what it could have said.

Illustration only (another field):
GOLD required: AP1 "Cold storage lowers spore counts", AP2 "The effect vanishes after 6 weeks"; verdict null.
ANSWER: "Spore counts fell in cold storage."
Output: {"coverage":[{"id":"AP1","covered":"yes"},{"id":"AP2","covered":"no"}],"verdict_agreement":"not_applicable","contradicts_gold":false}
