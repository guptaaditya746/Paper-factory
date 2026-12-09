# paperfactory: made-up papers with known facts

**Main system: `kgbench/`** (knowledge-guided papers and benchmark; see `kgbench/README.md` and `kgbench/CONTRACT.md`).
`grow/` (older number-only generator that built the `webis100` corpus) and `idea/` (older three-paper idea workflow) are
older tools; kgbench imports neither. The rest of this file describes the older Webis-style writer and `grow/`.

Plan: `docs/design/paper-generation-plan.md` (thesis repo). File shapes: `docs/design/paper-generation/contract.md`
and `formats/CONTRACT-NOTES.md`. Only model: `claude-haiku-5-5` through the Claude gateway (127.0.0.1:4199).

```
world.json (ir.py) + plans (outline.py, one donor form card each) + table specs (tables.py) + settings sheets
  -> per section, in the card's order: one writer call around ⟦R3⟧ markers and {R3} slots      writer.py
     -> code checks (checks.py: marker gate + 5 fixes) -> at most 2 repair calls
     -> one polish call, undone if any token changes or a check fails
  -> paper checks: repeated fact wording across sections (one repair), cross-references
  -> code fills tables, numbers, citations; strips markers; records positions                 assemble.py
  -> final checks: leftover tokens, gaps, real published values, positions, paper.schema.json,
     planned places found, difficulty level D1-D4 of every question fact (checks.difficulty)
```

## Run

    uv run paperfactory write --toy --out runs/toy-fake                    # fake writer, no model
    uv run paperfactory write --toy --writer haiku --out runs/toy-haiku    # Haiku via the gateway (cached)
    uv run paperfactory write --plan runs/webis-plan --papers P1,P15 --writer haiku --out runs/webis-pilot
                                                                           # from the fact planner's output
    uv run python -m paperfactory.run --toy --out DIR                      # the same
    uv run paperfactory lint|solve <input.yaml>                            # paper-builder's question input + solver
    uv run pytest -q src

## Older tool: grow the number corpus (code first, 8 Dec 2026)

    PYTHONPATH=src python -m paperfactory.grow write --out runs/webis-grow --workers 8   # world + 80 papers (Haiku via the Claude CLI)
    PYTHONPATH=src python -m paperfactory.grow export --run runs/webis-grow --domain webis100
    PYTHONPATH=src python -m paperfactory.grow questions --run runs/webis-grow --out ../../data/seed/webis100/questions

`grow/` adds papers whose tables look like the hard cases of real papers (two header levels, HTML tables with spans, row
groups, rank beside score, mean ± spread, intervals, footnote marks, units in headers, continued tables, rows damaged on
purpose, results only in prose, figures). Code makes the world, every number and every table; Haiku writes only the
prose around number tokens and may not type a digit; code checks, repairs once, rewrites a failing section alone, and
fills. `grow/questions.py` makes 34 question families with gold by code. No gateway is needed. See `grow/__init__.py`.

## Modules

| Module | What |
|---|---|
| `ir.py` | IR world: entity kinds, result facts (dataset, setting), collection facts, slots, statements, `check_world` |
| `tables.py` | table spec -> Markdown (final view with numbers, writer view with slot tokens); `check` |
| `outline.py` | form card -> sections and word targets; `make_plan`; `check` (plan vs card, world, tables) |
| `factplan.py` | fact planner output (`fact-plan-1`) -> IR plans, tables (by difficulty level), settings sheets, titles |
| `writer.py` | section requests, `FakeWriter`, `HaikuWriter` (modelcall), `write_paper` (write, repair, polish, fill) |
| `checks.py` | marker gate, the five writing fixes, repeats, cross-references, final text, real values |
| `assemble.py` | fill and positions |
| `run.py`, `cli.py` | input folder -> papers/*.md, *.json, report.json |
| `prompts/` | `section_v2.md` (levels D1-D4, table-only slots; v1 kept), `polish_v1.md` (versioned) |
| `formats/` | JSON Schemas + `validate`, `recheck` (from paper-builder) |
| `solve.py`, `lint.py`, `ops.py`, `facts.py`, `schema.py`, `schemas/` | paper-builder's question input, lint and solver |
| `plancheck.py`, `checkstep.py` | paper-builder's paragraph-level plan check and marker gate (for its own plans/drafts) |
| `text.py`, `quant.py`, `realism.py`, `stats.py` | merged text tools, number helpers, realism statistics |
| `forms.py` | donor form-card profiling (old field donors; the Webis pack builds its own cards) |
