Task: write one complete scientific paper in Markdown from the plan below. The paper is synthetic and written for a benchmark; it must read like a real paper of its kind.

Inputs
- IDEA: the research area of the whole collection.
- PLAN: the plan of the whole collection (`papers` with title, year, contribution; `cites` saying who cites whom and how).
- THIS PAPER: the id of the paper to write. Take its title, year and contribution from the plan.
- CITED: the only papers this paper cites; all are earlier than it. Each has `title`, `year`, `how` (how this paper relates to it) and `abstract` (the cited paper's own text, already written). Describe a cited paper only as its abstract allows.

IDEA:
{{idea}}

PLAN:
{{plan}}

THIS PAPER: {{paper_id}}

CITED:
{{cited}}

What to do
Write the paper as the plan's contribution describes it. Choose sections that fit the method (an experiment, a conceptual analysis, a survey, a case study...). No fixed structure is required. Give the paper its own concrete findings, arguments and details, as a real paper of that kind would. Keep them consistent with each other, with the plan, and with the cited papers.

Output: only the Markdown paper. First line `# <exact title>`. Then Abstract, Introduction, the sections you choose, a concluding section, References. Do not write a synthetic notice; it is added later.

Rules
0. This paper cites only the CITED papers, and every one of them is earlier than this paper. The other papers in PLAN, especially any with a later year, do not exist yet for this paper's authors: never mention them or their findings, in the text or in References, and write no year later than this paper's year. Give each cited paper exactly the title and year shown in CITED.
1. Explain how this paper builds on, tests, refines or disputes each cited paper, as the plan says.
2. Name each cited paper by its full title in the text and list it in References (title and year; no DOIs or URLs).
3. Do not print paper ids such as PaperA.
4. At least 1500 words. Write as a human author would, in flowing prose; avoid bullet lists for the main argument. Report numbers, tables and results the way a real paper does.
5. Results tables may be written as Markdown tables inside the text.
