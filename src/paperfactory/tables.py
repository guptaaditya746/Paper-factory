"""Table builder: a table spec (formats/table.schema.json) + the world -> a Markdown table (code only).

Two views of the same table:
- `render(spec, world, number, view="final")`: what the paper prints; each fact cell with the fact's own decimals
  ("0.712", "0.712 ± 0.031"), bold cells as **...**, a mark (e.g. a dagger) after the number;
- `render(..., view="writer")`: what the writer model sees; each fact cell as its slot token ({R12}, {R12} ±
  {R12.sd}), so the model can read the table and cite a number only through its slot.

`rows(spec, world, number)` also gives, per body row, the facts it holds and the row's final text, so the paper
records a table fact's position as its whole Markdown row. `check(spec, world, sheet)` returns plain-word problems:
unknown facts, a fact of another paper, ragged rows, and digits in label cells that are not settings-sheet values."""
from __future__ import annotations

from typing import Any

from paperfactory import formats, ir
from paperfactory.text import numbers_in

ALIGN = {"left": ":---", "right": "---:", "center": ":---:", None: "---"}


def _cell(cell: dict[str, Any], facts: dict[str, dict[str, Any]], view: str) -> str:
    if "text" in cell:
        return cell["text"].replace("|", "\\|")
    f = facts[cell["fact"]]
    if view == "writer":
        v, sd = "{" + f["id"] + "}", "{" + f["id"] + ".sd}"
    else:
        s = ir.slots_of(f)
        v, sd = s[f["id"]], s.get(f["id"] + ".sd", "")
    out = {"value": v, "spread": sd, "value_sd": f"{v} ± {sd}" if sd else v}[cell["field"]]
    return out + cell.get("mark", "")


def rows(spec: dict[str, Any], world: dict[str, Any], view: str = "final") -> list[tuple[str, list[str], list[str]]]:
    """(row text, fact ids in the row, cell texts) per body row."""
    facts = ir.facts_by_id(world)
    bold = {tuple(b) for b in spec.get("bold", [])}
    out = []
    for i, row in enumerate(spec["rows"]):
        cells = []
        for j, c in enumerate(row):
            t = _cell(c, facts, view)
            cells.append(f"**{t}**" if (i, j) in bold and t else t)
        out.append(("| " + " | ".join(cells) + " |", [c["fact"] for c in row if "fact" in c], cells))
    return out


def caption_line(spec: dict[str, Any], number: int) -> str:
    notes = f" {spec['notes']}" if spec.get("notes") else ""
    return f"**Table {number}.** {spec['caption']}{notes}"


def render(spec: dict[str, Any], world: dict[str, Any], number: int, view: str = "final") -> str:
    head = "| " + " | ".join(c["name"] for c in spec["columns"]) + " |"
    rule = "|" + "|".join(ALIGN[c.get("align")] for c in spec["columns"]) + "|"
    body = [r for r, _, _ in rows(spec, world, view)]
    return "\n".join([caption_line(spec, number), "", head, rule, *body])


def sheet_values(sheet: dict[str, Any] | None) -> set[str]:
    """Numbers the settings sheet allows in free text and label cells (canonical form)."""
    if not sheet:
        return set()
    vals = {str(d) for d in sheet.get("depths", [])}
    if sheet.get("runs"):
        vals.add(str(sheet["runs"]))
    if sheet.get("alpha") is not None:
        vals.add(format(sheet["alpha"], "g"))
    return vals


def check(spec: dict[str, Any], world: dict[str, Any], sheet: dict[str, Any] | None = None,
          extra: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """extra: further numbers allowed in label cells (the paper's own setting values, writer.paper_numbers)."""
    errs = formats.validate(spec, "table")
    if errs:
        return [f"{spec.get('id', '?')}: {e}" for e in errs]
    facts = ir.facts_by_id(world)
    names = sorted({n for e in world["entities"].values() for n in [e["name"], *e.get("aliases", [])]},
                   key=len, reverse=True)
    allowed = sheet_values(sheet) | set(extra)
    tid = spec["id"]
    for i, row in enumerate(spec["rows"]):
        if len(row) != len(spec["columns"]):
            errs.append(f"{tid}: row {i} has {len(row)} cells for {len(spec['columns'])} columns")
        for c in row:
            if "fact" in c:
                f = facts.get(c["fact"])
                if f is None:
                    errs.append(f"{tid}: row {i} names the unknown fact {c['fact']}")
                    continue
                if f["kind"] not in ("result", "collection", "count"):
                    errs.append(f"{tid}: {c['fact']} is a {f['kind']} fact; only result, collection and count facts "
                                "are table cells")
                paper = f.get("paper") or world["studies"].get(f.get("study", ""), {}).get("paper")
                if paper is not None and paper != spec["paper"]:
                    errs.append(f"{tid}: {c['fact']} belongs to paper {paper}, the table to {spec['paper']}")
                if c["field"] == "spread" and not f.get("spread"):
                    errs.append(f"{tid}: {c['fact']} has no spread")
            else:
                t = c["text"]
                for n in names:
                    t = t.replace(n, " ")
                for _, _, v in numbers_in(t):
                    if v not in allowed:
                        errs.append(f"{tid}: label cell {c['text']!r} holds the number {v}, which is not a "
                                    "settings-sheet value; make it a fact cell")
    for b in spec.get("bold", []):
        if b[0] >= len(spec["rows"]) or b[1] >= len(spec["columns"]):
            errs.append(f"{tid}: bold cell {b} is outside the table")
    return errs
