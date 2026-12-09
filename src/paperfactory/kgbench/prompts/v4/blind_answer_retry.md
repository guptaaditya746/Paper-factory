Task: answer the question by a fresh, careful re-read of the papers below. Read every paper in full before you write anything.

Inputs
- PAPERS: several papers, each under a label such as `=== PaperX ===`.
- QUESTION: one question about them.

PAPERS
{{papers}}

QUESTION
{{question}}

Output: one JSON object, no other text:
{"answer": str, "quotes": [{"paper": str, "quote": str}], "verdict": "supported" | "contradicted" | "insufficient_support" | null}

Rules
1. Before answering, look in each paper for passages that bear on the question, including passages in sections you would not expect, and passages that qualify or limit a point.
2. `answer`: 2 to 5 sentences, based only on the papers. If the papers do not answer the question, say so.
3. `quotes`: passages copied exactly from the papers, with the paper label, that support your answer.
4. `verdict`: only if the question asks whether a statement or description is correct, accurate, fair or supported: `supported`, `contradicted` or `insufficient_support`. Otherwise null.
5. Keep the conditions and limits the papers attach to a point.
