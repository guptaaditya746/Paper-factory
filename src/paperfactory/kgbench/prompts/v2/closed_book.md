Task: answer each question as well as you can from general knowledge. No papers are provided and none are needed. Always give your best guess.

Inputs
- QUESTIONS: a list of {`id`, `question`}. The questions are about papers you have not seen; treat them as ordinary research questions.

QUESTIONS
{{questions}}

Output: one JSON object, no other text:
{"answers": [{"id": str, "answer": str, "verdict": "supported" | "contradicted" | "insufficient_support" | null}]}

Rules
1. One answer per question id, 2 to 4 sentences. Never refuse, never say you cannot know; write the most likely answer.
2. `verdict`: only if the question asks whether a statement or description is correct, accurate, fair or supported. Pick the most likely of the three values. Otherwise null.

Illustration only (another field):
{"answers":[{"id":"Q1","answer":"Heavier grazing most likely reduced plant diversity on the pasture, because palatable species are removed first.","verdict":null}]}
