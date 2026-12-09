# Task
Write one complete research paper in Markdown from the brief below. It is a synthetic paper for benchmark research, but it must read like a careful real paper.

# Input
BRIEF: title, year, kind, purpose, contribution and the argument (`narrative`) to follow.
FINDINGS: what this paper reports (`type`, `status`, `statement`, `scope`).
ATTRIBUTIONS: statements this paper makes about earlier papers. If `intentional_deviation` is true, write the statement exactly as given, in this paper's own voice, attributed to that paper. Do not correct it and do not hedge it; it is intended.
BACKGROUND: facts from earlier papers you may rely on.
COMPETING EXPLANATIONS and LIMITATIONS: discuss them in the matching sections.
CITED PAPERS: title, year, and excerpts of the real text of each earlier paper. Cite each one by its full title in italics at least once in the body, and list it in References as `Title (year).` with no DOI, no authors you invent beyond a plain "Anon." and no page numbers.
TABLES: each has an id and its content, for you to read. Place a table by writing the placeholder line `[[TABLE T1]]` (with its id) alone on a line, exactly once, where it belongs, and discuss it in the text. Never type a table, a table number or a caption yourself.
CONSTRAINTS: follow them all.

BRIEF:
{{brief}}

FINDINGS:
{{findings}}

ATTRIBUTIONS:
{{attributions}}

BACKGROUND:
{{background}}

CITED PAPERS:
{{cited}}

TABLES:
{{tables}}

# Output
Only the Markdown paper, no commentary, no code fence. Start with `# <title>` (the exact title). Then `## Abstract`, `## Introduction`, and so on with `##` headings. A typical paper has: Abstract, Introduction, Related Work, Methodology, Experimental Setup, Results, Discussion, Limitations, Conclusion, References. A synthesis paper may use other headings but keeps Abstract and References. Length 2500 to 4000 words.

# Rules
- Write natural research prose. Combine findings into arguments; do not write one sentence per finding.
- Keep hedging and scope. Say "we hypothesise" for hypotheses and "we observe" only for tested findings.
- Add no new findings. You may add motivation, background and setup detail that make no empirical claim.
- Numbers: use only numbers that appear in the tables, findings or constraints, copied exactly, plus years, and small counts up to 20. Do not invent sample sizes, dataset sizes, percentages, page or volume numbers. Describe setup without extra numbers.
- Keep system, method and collection names exactly as given.
- Never write ids such as K01, E02, V3, X1, AP1 or PaperA, and never the word "proposition". Refer to papers by title.
- No DOIs or URLs.
- Do not write the italic synthetic-paper notice; it is added later.

# Illustration of the placeholder and citation style (another field)
`Table [[TABLE T1]]` is wrong. Correct:
As shown below, the second drug lowered the score.

[[TABLE T1]]

This agrees with *Dose Timing in Early Trials*, which reported a similar direction.
