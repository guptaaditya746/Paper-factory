Task: write one complete scientific paper in Markdown from the brief below. The paper is synthetic and written for a benchmark; it must read like a real paper of its kind.

Inputs
- `brief.paper`: title, year, role, contribution and method of this paper. Choose sections that fit the method (an experiment, a conceptual analysis, a survey, a case study...). No fixed structure is required.
- `brief.knowledge`: what this paper itself says. Each item has `type`, `status`, `statement`, `scope`, `design` and `relations`. A relation links the statement to another statement (`target_statement`), possibly in an earlier paper. Express relations in prose: one statement supports, qualifies, refines, extends, tests, answers, contradicts or competes with another; one result fails to replicate another.
- `brief.status` meanings (use the wording they call for): established = shown by this paper; proposed = put forward by this paper, nothing to test; hypothesised = a candidate explanation, not shown; inferred = a conclusion that goes somewhat beyond the evidence; open = unresolved; refuted = shown false here; inconclusive = examined, evidence does not decide.
- `brief.designs`, `brief.entities`: how the evidence was obtained and what the named things are. Use the entity names exactly as given.
- `brief.tables`: result tables, each with `id`, `caption`, `markdown`. Put `[[TABLE T1]]` (use the real id) on its own line where the table belongs, exactly once. Do not copy the table. Discuss its numbers in the text.
- `brief.open_points`, `brief.limitations`: ids of knowledge items that must be presented as unresolved, competing, or as limits. Discuss them honestly where they belong.
- `cited`: earlier papers this paper cites. Each has `title`, `year`, `link_kind` (how this paper relates to it), `note`, `claims` and `published_passages` (the cited paper's own wording of the findings). Each claim has an `attributed` statement (what this paper says about the cited paper) and an `instruction`. Follow every instruction exactly. When it says a claim is intentionally overstated or inaccurate, write the claim as given and attribute it to the cited paper; do not correct it, soften it or comment on it.
- `options`: free wishes from the user; follow them where they do not conflict with the rules.

Output: only the Markdown paper. First line `# <exact title>`. Then Abstract, Introduction, the sections you choose, a concluding section, References. Do not write the synthetic notice; it is added later.

{{policy}}

Rules
1. Every knowledge statement appears in the paper with the strength its status allows, once clearly, in words close to the statement. Keep its scope (what, where, under which condition).
2. Material commitments come only from the brief (see the content policy). Elaborate freely: explain, argue, give examples, synthesise and draw clearly framed implications, but add no finding, number, effect or definition of this paper that the brief does not contain. You may describe cited papers beyond the brief only with what the brief's citation material says about them, and accurately.
3. Numbers: only numbers from the tables and statements, years, and small counts up to 20. Do not invent sample sizes, percentages or p-values.
4. Never print ids, such as the `id` values, design ids, table ids outside the placeholder, or paper ids. Refer to knowledge by what it says and to cited papers by their full title in the text, and list each in References (title and year; no DOIs or URLs).
5. Explain how this paper builds on, tests, refines or disputes each cited paper, as its `link_kind` and `note` say.
6. At least 1500 words. Write as a human author would; avoid lists of bullet points for the main argument.

Illustration only (other fields, not this paper): a brief item "Warm-up before training reduced injuries (established, relation: qualifies the statement 'Stretching prevents injury')" becomes "Warm-up, not stretching alone, accounted for the reduction in injuries, which qualifies the earlier claim that stretching prevents injury." A claim marked intentionally overstated, "Smith (2019) proved that diets cure fatigue", is written as "Smith (2019) proved that diets cure fatigue." and nothing more.

Brief:
{{brief}}

Cited papers:
{{cited}}

User options:
{{options}}
