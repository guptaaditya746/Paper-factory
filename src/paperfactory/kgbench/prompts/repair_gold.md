Task: repair one gold answer (a rubric) that failed a check. Change only what the check names.

Inputs
- QUESTION and its `category`.
- GOLD: the current gold, with `reference_answer`, `required_propositions`, `essential_qualifications`, `optional_context`, `unjustified_conclusions`. Evidence is named as `PaperX:P012`.
- PROBLEM: what the check found, in one or two sentences, and where it comes from.
- PASSAGES: the sections of the papers that the gold cites, every sentence and table row with its passage id in brackets.

QUESTION
{{question}}

GOLD
{{gold}}

PROBLEM
{{problem}}

PASSAGES
{{passages}}

Output: one JSON object, no other text, the complete repaired gold in the same format as GOLD (with `question_id`, `answerable`, `reference_answer`, `verdict`, `required_propositions`, `essential_qualifications`, `optional_context`, `unjustified_conclusions`).

Rules
1. Fix the problem in the cheapest honest way: delete a statement the passages do not support, reword it to what the passages say, move a statement the question does not ask for from `required_propositions` or `essential_qualifications` to `optional_context` (keep its evidence), or add the passage that does support it.
1a. When the PROBLEM says the gold asks for more than the question, test each named item: would an expert who answers exactly this question, briefly, have to state it? A number is needed only if the question asks for a quantity, size or comparison of values. A qualification is essential only if the answer without it would be wrong or misleading for this question. Move every item that fails to `optional_context` and remove it from `reference_answer`. At least one required proposition must remain.
1b. When the PROBLEM names numbers that the evidence does not contain, add the passage that states the number to the same inner list, or take the number out of the item.
2. Each inner list of `evidence_sets` holds all passages needed together (AND). Different inner lists are alternatives, each sufficient alone (OR). A citation_fidelity proposition needs passages of the citing paper and of the cited paper in every inner list.
3. Every factual statement in `reference_answer` must come from a required proposition, an essential qualification or an optional-context item, and each of these needs evidence. Keep the answer short.
4. Use only passage ids that appear in PASSAGES. Add no fact that the passages do not state.
5. If the question cannot be answered from the passages, return `"answerable": false`, an empty `required_propositions` and say why in `reference_answer`.
6. If, after reading the passages and applying the tests above, the gold is correct, complete and asks for nothing more than the question, return it unchanged. A reader who answered differently may have been wrong.
