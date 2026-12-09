"""grow: more made-up Webis-style papers, code first (8 Dec 2026).

Why: the first Webis set has 20 papers with small, regular pipe tables. `grow` adds papers whose tables look like
the hard cases of real papers (two header levels, row groups, rank beside score, mean ± spread, intervals, footnote
marks, units in headers, continued tables, results only in prose, figures) while the answer key stays exact.

    world.py      code only: research lines, papers, every number, every table (truth grid), setup facts
    render.py     truth grid -> Markdown pipe table or HTML table (with offsets of every printed number)
    write.py      Haiku writes the prose of one paper around slots {F12} and placeholders [[T2]]; code checks it,
                  asks for one repair, else falls back to plain code sentences; code fills numbers and tables
    questions.py  question families with gold by code from the fact table
    __main__.py   python -m paperfactory.grow world|write|questions|export

Rule kept from paper-factory: numbers are made by code, never by the writer model. The writer may not type a digit.
"""
