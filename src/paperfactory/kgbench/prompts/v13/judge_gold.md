Task: for each item, judge whether a gold answer is a good answer key for its question. You see the question, the gold and the evidence passages; judge only these three things.

Inputs
- ITEMS: a list; each item has an `id` and the three fields below (`question`, `gold`, `passages`). Judge each item on its own; items have nothing to do with each other.
- QUESTION.
- GOLD: `reference_answer`, `verdict`, `required_propositions` (each `id`, `meaning`, `evidence_sets`), `essential_qualifications` and `optional_context` (each `text`, `evidence_sets`), `unjustified_conclusions`. In `evidence_sets`, each inner list holds passages needed together (AND); different inner lists are alternatives, each sufficient alone (OR).
- PASSAGES (`passages`): the passages the gold cites, each {`id`, `paper`, `section`, `quote`, `paragraph`}. `paragraph` is the surrounding text (a table row comes with its table); a paragraph that repeats an earlier passage's is marked "same paragraph as ...".

ITEMS
{{items}}

Output: one JSON object, no other text:
{"results": [{"id": str, "unambiguous": bool, "gold_supported_by_passages": bool, "qualifications_needed_kept": bool, "note": str}]}

One result per item id.

Rules
1. `unambiguous`: true if a careful reader would take the question to ask one thing, and the required propositions are what that question asks for. False if the question can reasonably be read two ways with different answers.
2. `gold_supported_by_passages`: true if every required proposition, every essential qualification, every optional-context item and every factual statement of the reference answer follows from the passages of its own evidence set (all passages of one inner list together, and each alternative on its own), and the verdict, if any, matches them. False if something is not in the passages, goes beyond them, or needs passages that its evidence set does not list.
3. `qualifications_needed_kept`: true if `essential_qualifications` include every caveat that the passages attach to the points the gold relies on AND whose absence would make a reference answer misleading or fail the question. False only if such a caveat is missing. A caveat that a correct answer can leave out is not required, and a short answer is not a defect; do not ask for more detail than the question needs.
4. `note`: one short sentence naming the reason for any false.

Illustration only (another field):
Item Q1: question "What did the tree-ring study conclude about the 1816 summer?"; gold says "It was the coldest of the century"; passage says "among the three coldest summers".
Output: {"results":[{"id":"Q1","unambiguous":true,"gold_supported_by_passages":false,"qualifications_needed_kept":true,"note":"Passage says among the three coldest, not the coldest."}]}
