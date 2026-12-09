Task: answer each question from your own general knowledge only. You do not have the papers; they are about made-up studies, so say when you would only be guessing.

QUESTIONS
{{questions}}

Output: one JSON object {"answers": [ ... ]}, one entry per question:
{"id": str, "answer": str, "confident": bool}

Rules
1. `answer`: 1-3 sentences. If you cannot know the answer without the papers, write "cannot know without the papers".
2. `confident` is true only if the answer is a general fact that holds regardless of any specific paper.

Illustration of the format only:
{"answers":[{"id":"Q0","answer":"Water boils at 100 C at sea level.","confident":true}]}

Return only the JSON.
