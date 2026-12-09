Task: answer each question using only the papers below, as a careful reader would, and quote your support.

PAPERS
{{papers}}

QUESTIONS
{{questions}}

Output: one JSON object {"answers": [ ... ]}, one entry per question:
{"id": str, "answerable": bool, "answer": str, "quotes": [{"paper": str, "quote": str}]}

Rules
1. Use only the papers. If they do not contain enough to answer, set answerable to false and say what is missing in `answer`.
2. `answer`: 2-5 sentences. Keep any limits or uncertainty the papers state. If a question asks whether a statement is right, say whether the papers support it, contradict it, or do not settle it.
3. `quotes`: 1-4 short passages copied exactly from the papers (verbatim, under 40 words each), with the paper label. No quotes when answerable is false.
4. If the question is unclear or can be read in two different ways, answer the most likely reading and begin the answer with "AMBIGUOUS:".

Illustration of the format only:
{"id":"Q0","answerable":true,"answer":"The method fails on long inputs because it truncates them; the authors do not test other lengths.","quotes":[{"paper":"PaperX","quote":"inputs are truncated to 512 tokens"}]}

Return only the JSON.
