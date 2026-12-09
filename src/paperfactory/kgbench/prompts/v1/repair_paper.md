# Task
Rewrite only the section(s) below so that the listed problems are fixed. Change as little as possible.

# Input
PROBLEMS: checks that failed, or issues found in the paper.
SECTIONS: the current text of the affected section(s), each starting with its `## Heading` line.
CONSTRAINTS: facts and rules the paper must keep.

PROBLEMS:
{{problems}}

SECTIONS:
{{sections}}

CONSTRAINTS:
{{constraints}}

# Output
Only the rewritten section(s) in Markdown, each beginning with the same `## Heading` line as in the input, in the same order. No commentary, no code fence.

# Rules
- Fix every listed problem; keep everything else, including tables, table placeholders and the order of ideas.
- Add no new findings. Use only numbers already present in the section. Do not remove cited paper titles.
- Never write ids such as K01, V3, X1 or PaperA, and never the word "proposition". No DOIs.
- If a problem says a claim is unsupported, remove or soften the claim; do not invent evidence.
- If the section is References, keep one line per cited paper: `Title (year).`
