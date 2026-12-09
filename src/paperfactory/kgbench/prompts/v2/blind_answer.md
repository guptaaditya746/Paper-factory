Task: answer the question using only the papers below.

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
1. `answer`: 2 to 5 sentences, based only on the papers. If the papers do not answer the question, say so in `answer`.
2. `quotes`: the passages that support your answer, copied exactly from the papers, with the paper label. Use the labels exactly as written.
3. `verdict`: only if the question asks whether a statement or description is correct, accurate, fair or supported. Then give `supported`, `contradicted` or `insufficient_support`. Otherwise null.
4. Keep the conditions and limits the papers attach to a point.

Illustration only (another field):
QUESTION: Does the second survey fairly state the first survey's finding on tidal pool snails?
{"answer":"The first survey found snails mostly in shaded pools; the second says snails prefer all pools with algae, which is broader than the first survey supports.","quotes":[{"paper":"PaperX","quote":"snails were found mostly in shaded pools"}],"verdict":"insufficient_support"}
