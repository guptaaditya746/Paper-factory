Task: turn a research idea into a coherent plan for a small collection of related scientific papers.

Input
- IDEA: free text describing a research area or question, plus optional user wishes in "options".
- N_PAPERS: how many papers the collection must contain.

IDEA:
{{idea}}

N_PAPERS: {{n_papers}}

What to produce
1. One shared research problem and the key concepts.
2. Two or more competing or complementary hypotheses (ids H1, H2, ...).
3. Exactly N_PAPERS papers (ids PaperA, PaperB, ... in order). Each has a title, a year, a kind and a contribution.
   Kinds: original, replication, extension, competing, ablation, critique, synthesis.
   Choose the kinds that fit the idea; they need not follow a fixed pattern. Every paper must add something
   different from the others: its contribution must be distinct.
4. Relations between papers. "from" is the later paper, "to" is the earlier paper it builds on or reacts to.
   Kinds: extends, replicates, critiques, competes, synthesises, cites. A paper may only relate to an earlier paper
   (higher year points to lower year), except "competes", which may link papers of the same year.
5. One or two experiments per paper (ids X1, X2, ...), each with the paper id and a goal.
6. Expected findings (some may be mixed or uncertain), limitations that will keep some conclusions open,
   and question opportunities (things a reader could be asked that need several papers).
7. Follow the user wishes in options when they are given.

Output: JSON only, exactly this shape.
{"problem": "string",
 "concepts": ["string"],
 "hypotheses": [{"id": "H1", "text": "string"}],
 "papers": [{"id": "PaperA", "title": "string", "year": 2019,
             "kind": "original|replication|extension|competing|ablation|critique|synthesis",
             "contribution": "string"}],
 "relations": [{"from": "PaperB", "to": "PaperA",
                "kind": "extends|replicates|critiques|competes|synthesises|cites"}],
 "experiments": [{"id": "X1", "paper": "PaperA", "goal": "string"}],
 "expected_findings": ["string"],
 "limitations": ["string"],
 "question_opportunities": ["string"]}

Illustration only (another field; short): idea "does mulching reduce soil water loss?" could give PaperA (original,
2016, mulch vs bare soil), PaperB (critique, 2018, argues the effect is due to shading), PaperC (synthesis, 2021).

Rules
- Papers are listed in order of year, oldest first. Years are integers.
- Use only the ids described above. Every relation and experiment refers to an existing paper id.
- Do not invent real authors, real citations or real institutions.
