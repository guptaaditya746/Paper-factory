"""Question-driven fact planner (plan phase 4; docs/design/paper-generation/facts-and-questions.md).

Questions come first. For each question Sonnet (`claude-sonnet-5-5`, Claude gateway) proposes the facts it needs and
look-alike traps as JSON, never numbers or gold (propose.py, prompts/propose_v1.md). Code checks each proposal and
asks for at most 2 repairs (check.py), freezes new names and ranges, assigns facts to the ~20 papers, draws every
number by rule, and derives gold with export/gold.py (build.py).

    uv run paperfactory plan-facts --questions inputs/webis/questions.yaml --out runs/webis-plan --seed 7
"""
