"""Truth grid -> the text of a table (Markdown pipe table or HTML table) with the place of every printed number.

    block, places = table(t, by_fact, caption_below=False)
    # places: [(fact id, start, end)] relative to `block`; block[start:end] == fact["shown"]

Layouts (t["layout"]):
  pipe    one header line; a header path of two levels is joined with a space
  flat2   pipe table whose first header level stands in the header line (group name once, then empty cells) and
          whose second level is the first body line: what a PDF converter often makes of a two-level header
  html    <table> with colspan/rowspan for header groups
Options: grouping "rows" (a line that only names the group before its rows) or "span" (HTML only: a first column
whose cell spans the group's rows); cont = k (rows from k on go to a second block "Table N (continued)" with the
header repeated); notes (footnote lines under the table); damage on purpose:
  shift   one row gets an extra empty cell after the label, so its values sit one column too far right
  fused   one row has two neighbouring cells run together in one cell, so the row is one cell short
A damaged row's facts get where["damaged"] = kind. The numbers are all still printed.
"""
from __future__ import annotations

import html as html_
import re

SUP = "‡†§*"


def _md(s: str) -> str:
    return s.replace("|", "\\|")


def _html(s: str) -> str:
    s = html_.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return re.sub(f"([{re.escape(SUP)}]+)$", r"<sup>\1</sup>", s) if s and s[-1] in "‡†§" else s


def _levels(cols: list[list[str]]) -> int:
    return max(len(c) for c in cols)


def _row_cells(t: dict, ri: int, conv) -> list[tuple[str, str | None]]:
    """The cells of one body row as (text, fact id), with the planned damage applied."""
    r = t["rows"][ri]
    cells = [(conv(c["text"]) if c else "–", c["fact"] if c else None) for c in r["cells"]]
    dmg = t.get("damage")
    if dmg and dmg["row"] == ri:
        lc = t["label_col"]
        if dmg["kind"] == "shift":
            cells.insert(lc + 1, ("", None))
        else:
            a, b = cells[lc + 1], cells[lc + 2]
            cells[lc + 1:lc + 3] = [(f"{a[0]} {b[0]}", (a[1], b[1]))]
    return cells


def _parts(t: dict) -> list[list[int]]:
    rows = list(range(len(t["rows"])))
    return [rows[:t["cont"]], rows[t["cont"]:]] if t["cont"] else [rows]


def _find(start: int, cell: str, fid, by: dict, places: list) -> None:
    """Record where each fact's number stands; `start` = offset of `cell` in the block."""
    pos = 0
    for one in (fid if isinstance(fid, tuple) else (fid,)):
        if one is None:
            continue
        shown = by[one]["shown"]
        at = cell.index(shown, pos)
        places.append((one, start + at, start + at + len(shown)))
        pos = at + len(shown)


def _pipe(t: dict, rows: list[int], by: dict, flat2: bool) -> tuple[str, list]:
    cols, out, places = t["cols"], [], []
    if flat2:
        top, seen = [], None
        for c in cols:
            top.append("" if len(c) == 2 and c[0] == seen else c[0])
            seen = c[0] if len(c) == 2 else None
        out.append("| " + " | ".join(_md(x) for x in top) + " |")
    else:
        out.append("| " + " | ".join(_md(" ".join(c)) for c in cols) + " |")
    out.append("|" + "|".join(":---" if i <= t["label_col"] else "---:" for i in range(len(cols))) + "|")
    if flat2:
        out.append("| " + " | ".join(_md(c[1]) if len(c) == 2 else "" for c in cols) + " |")
    text = "\n".join(out) + "\n"
    group = None
    for ri in rows:
        r = t["rows"][ri]
        if t["grouping"] == "rows" and r["group"] != group:
            group = r["group"]
            text += "| " + " | ".join([f"*{_md(group)}*"] + [""] * (len(cols) - 1)) + " |\n"
        text += "|"
        for cell, fid in _row_cells(t, ri, _md):
            text += " "
            _find(len(text), cell, fid, by, places)
            text += cell + " |"
        text += "\n"
    return text, places


def _htmlt(t: dict, rows: list[int], by: dict) -> tuple[str, list]:
    cols, places = t["cols"], []
    span = t["grouping"] == "span"
    two = _levels(cols) == 2
    rs = ' rowspan="2"' if two else ""
    text = "<table>\n<thead>\n<tr>"
    if span:
        text += f"<th{rs}>Group</th>"
    i = 0
    while i < len(cols):
        c = cols[i]
        if len(c) == 1:
            text += f"<th{rs}>{_html(c[0])}</th>"
            i += 1
        else:
            j = i
            while j < len(cols) and len(cols[j]) == 2 and cols[j][0] == c[0]:
                j += 1
            text += f'<th colspan="{j - i}">{_html(c[0])}</th>'
            i = j
    text += "</tr>\n"
    if two:
        text += "<tr>" + "".join(f"<th>{_html(c[1])}</th>" for c in cols if len(c) == 2) + "</tr>\n"
    text += "</thead>\n<tbody>\n"
    group = None
    for ri in rows:
        r = t["rows"][ri]
        lead = ""
        if r["group"] != group and t["grouping"]:
            group = r["group"]
            if t["grouping"] == "rows":
                text += f'<tr><td colspan="{len(cols)}"><i>{_html(group)}</i></td></tr>\n'
            else:
                n = sum(1 for x in rows if t["rows"][x]["group"] == group)
                lead = f'<td rowspan="{n}">{_html(group)}</td>'
        text += "<tr>" + lead
        for cell, fid in _row_cells(t, ri, _html):
            text += "<td>"
            _find(len(text), cell, fid, by, places)
            text += cell + "</td>"
        text += "</tr>\n"
    return text + "</tbody>\n</table>\n", places


def table(t: dict, by: dict, caption_below: bool = False) -> tuple[str, list[tuple[str, int, int]]]:
    """The whole table as it stands in the paper: caption, grid (one or two blocks), footnote lines."""
    block, places = "", []
    parts = _parts(t)
    if t.get("damage"):
        for c in t["rows"][t["damage"]["row"]]["cells"]:
            if c and c["fact"]:
                by[c["fact"]]["where"]["damaged"] = t["damage"]["kind"]
    for k, rows in enumerate(parts):
        cap = f"**Table {t['n']}{' (continued)' if k else ''}.** {t['caption'] if not k else ''}".rstrip()
        grid, pl = (_htmlt(t, rows, by) if t["layout"] == "html" else _pipe(t, rows, by, t["layout"] == "flat2"))
        if k:
            block += "\n"
        if not caption_below:
            block += cap + "\n\n"
        places += [(f, a + len(block), b + len(block)) for f, a, b in pl]
        block += grid
        if caption_below:
            block += "\n" + cap + "\n"
    if t["notes"]:
        block += "\n" + "\n".join(f"{m} {txt}" for m, txt in t["notes"]) + "\n"
    return block, places


def figure(g: dict, paper: str) -> str:
    return f"![Figure {g['n']}](figures/{paper}-fig{g['n']}.png)\n\n**Figure {g['n']}.** {g['caption']}\n"
