Task: for each item, judge whether a gold answer is a good answer key for its question. You see the question, the gold and the evidence passages; judge only these four things.

Inputs
- ITEMS: a list; each item has an `id` and the three fields below (`question`, `gold`, `passages`). Judge each item on its own; items have nothing to do with each other.
- QUESTION.
- GOLD: `reference_answer`, `verdict`, `required_propositions` (each `id`, `meaning`, `evidence_sets`), `essential_qualifications` and `optional_context` (each `text`, `evidence_sets`), `unjustified_conclusions`. In `evidence_sets`, each inner list holds passages needed together (AND); different inner lists are alternatives, each sufficient alone (OR).
- PASSAGES (`passages`): the passages the gold cites, each {`id`, `paper`, `section`, `quote`, `paragraph`}. `paragraph` is the surrounding text (a table row comes with its table); a paragraph that repeats an earlier passage's is marked "same paragraph as ...".

ITEMS
{{items}}

Output: one JSON object, no other text:
{"results": [{"id": str, "unambiguous": bool, "gold_supported_by_passages": bool, "qualifications_needed_kept": bool, "minimal": bool, "not_needed": [str], "note": str}]}

One result per item id.

Rules
1. `unambiguous`: true if a careful reader would take the question to ask one thing, and the required propositions are what that question asks for. False if the question can reasonably be read two ways with different answers.
2. `gold_supported_by_passages`: true if every required proposition, every essential qualification, every optional-context item and every factual statement of the reference answer follows from the passages of its own evidence set (all passages of one inner list together, and each alternative on its own), and the verdict, if any, matches them. False if something is not in the passages, goes beyond them, or needs passages that its evidence set does not list.
3. `qualifications_needed_kept`: true if `essential_qualifications` include every caveat that the passages attach to the points the gold relies on AND whose absence would make a reference answer misleading or fail the question. False only if such a caveat is missing. A caveat that a correct answer can leave out is not required, and a short answer is not a defect; do not ask for more detail than the question needs.
4. `minimal`: true if the gold demands nothing the question does not ask for. Check each required proposition: would an expert who answers exactly this question, briefly, have to state it? A number is needed only if the question asks for a quantity, size or comparison of values; an outcome is not needed by a question about a procedure. Check each essential qualification: delete it; if the reference answer is then still correct and not misleading for this question, it was not essential. An item that repeats another item is not needed either. False if any required proposition or essential qualification fails this check; list the failing ones in `not_needed`, each by its id (`AP2`) or, for a qualification, by its first words. `[]` when `minimal` is true. Do not list an item only because it is hard; list it because the question does not ask for it.
5. `note`: one short sentence naming the reason for any false.

Illustration only (another field):
Item Q1: question "What did the tree-ring study conclude about the 1816 summer?"; gold says "It was the coldest of the century"; passage says "among the three coldest summers".
Output: {"results":[{"id":"Q1","unambiguous":true,"gold_supported_by_passages":false,"qualifications_needed_kept":true,"minimal":true,"not_needed":[],"note":"Passage says among the three coldest, not the coldest."}]}
Item Q2: question "How were the tree cores dated?"; gold requires AP1 "Rings were counted under a microscope and cross-matched between trees" and AP2 "The cores gave a mean summer temperature of 14.1 degrees"; essential qualification "Only 12 trees were sampled"; the passages state all three.
Output: {"results":[{"id":"Q2","unambiguous":true,"gold_supported_by_passages":true,"qualifications_needed_kept":true,"minimal":false,"not_needed":["AP2","Only 12 trees"],"note":"The question asks for the dating procedure; the temperature result and the sample size are not part of it."}]}
