Task: judge whether a gold answer is a good answer key for its question. You see the question, the gold and the evidence passages; judge only these three things.

Inputs
- QUESTION.
- GOLD: `reference_answer`, `verdict`, `required_propositions` (each `id`, `meaning`, `evidence_sets`), `qualifications`, `unjustified_conclusions`.
- PASSAGES: the passages the gold cites, each {`id`, `paper`, `section`, `quote`, `paragraph`}.

QUESTION
{{question}}

GOLD
{{gold}}

PASSAGES
{{passages}}

Output: one JSON object, no other text:
{"unambiguous": bool, "gold_supported_by_passages": bool, "qualifications_needed_kept": bool, "note": str}

Rules
1. `unambiguous`: true if a careful reader would take the question to ask one thing, and the required propositions are what that question asks for. False if the question can reasonably be read two ways with different answers.
2. `gold_supported_by_passages`: true if every required proposition and the reference answer follow from the passages (with the evidence sets the gold names), and the verdict, if any, matches them. False if something is not in the passages or goes beyond them.
3. `qualifications_needed_kept`: true if the `qualifications` include every caveat that the passages and their paragraphs attach to the points the gold relies on. False if an important caveat is missing.
4. `note`: one short sentence naming the reason for any false.

Illustration only (another field):
Question: "What did the tree-ring study conclude about the 1816 summer?" Gold says "It was the coldest of the century". Passage says "among the three coldest summers".
Output: {"unambiguous":true,"gold_supported_by_passages":false,"qualifications_needed_kept":true,"note":"Passage says among the three coldest, not the coldest."}
