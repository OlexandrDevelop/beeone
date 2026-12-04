# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A regulated report on its approved blank (2026-11-24: «хіба податкова декларація так виглядає?»).

The blanks are the spreadsheets of the forms of the user's 1С (dev/tools/onec_blank.py → blanks/*.json): the grid of the
columns, the cells with the texts of the form, the merges, the borders, the fonts and the named value cells — the names
are the fields of the XML of ДПС (R11GA, HNAME…). `html(blank, values)` draws the blank with the values in their cells.
"""

import json
import os
import re
from functools import lru_cache

from frappe.utils import escape_html

HERE = os.path.dirname(__file__)
PX = 1.15  # a unit of the 1С column width in pixels (as 1С draws it); the print scales the blank to the width of A4
# the line of a border by its kind in 1С: thin lines print solid as on the approved blanks, the thick ones 2 px
BORDER = {"0": "1px solid #000", "1": "1px solid #000", "2": "1px solid #000", "3": "2px solid #000",
          "4": "1px solid #000", "5": "2px solid #000"}
HALIGN = {"0": "left", "2": "right", "6": "center", "4": "justify"}
VALIGN = {"0": "top", "8": "bottom", "24": "middle"}


@lru_cache(maxsize=64)
def load(name):
    """{"source", "sheets": [blank…]} of the kind, None when there is no blank."""
    path = os.path.join(HERE, f"{name}.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for sheet in data["sheets"]:
        sheet["rows"] = {int(r): {"h": v["h"], "cells": {int(c): x for c, x in v["cells"].items()}}
                         for r, v in sheet["rows"].items()}
        sheet["formats"] = {int(k): v for k, v in sheet["formats"].items()}
    return data


KEEP = ("Штампик", "ОбластьПечати", "ПредупреждениеОПечати", "КодСтроки", "МногострочнаяЧасть")
PLACEHOLDERS = {"0", "0,00", "0.00", "00010101000000", "0,0"}


def _print_area(blank):
    """(last column, last row) of the print area of the blank (the named areas «ОбластьПечати…»)."""
    cols = blank["names"].get("ОбластьПечатиПоШирине") or blank["names"].get("ОбластьПечати")
    rows = blank["names"].get("ОбластьПечатиПоВысоте") or blank["names"].get("ОбластьПечати")
    last_col = cols[2] if cols and cols[2] >= 0 else len(blank["columns"]) - 1
    last_row = rows[3] if rows and rows[3] >= 0 else (max(blank["rows"]) if blank["rows"] else 0)
    return min(last_col, len(blank["columns"]) - 1), last_row


def _font(blank, index):
    if index is None or index >= len(blank["fonts"]):
        return "font-size:8pt"
    weight, size, family = blank["fonts"][index]
    bold = weight == 1 or family.startswith("b7438842")
    pt = {0: 8, 1: 7, 2: 10 if weight == 1 else 8}.get(size, 8)
    bold = bold or size == 2
    return f"font-size:{pt}pt;{'font-weight:700;' if bold else ''}"


def _style(blank, fmt):
    f = blank["formats"].get(fmt) or {}
    css = [_font(blank, f.get("font"))]
    for side, value in zip(("left", "top", "right", "bottom"), f.get("b") or []):
        if value is not None:
            css.append(f"border-{side}:{BORDER.get(value, '1px solid #000')}")
    css.append(f"text-align:{HALIGN.get(f.get('ha'), 'left')}")
    css.append(f"vertical-align:{VALIGN.get(f.get('va'), 'middle')}")
    # a cell without «wrap» spills its text over the empty cells to the right, as in 1С
    css.append("white-space:pre-wrap" if f.get("wrap") == "3" else "white-space:pre;overflow:visible")
    return ";".join(css)


def html(blank, values=None, title=""):
    """The blank as an HTML table; `values` {name of a cell: text} go to the named cells (the first cell of the area)."""
    values = values or {}
    at = {}
    # the cells for the values are empty on the blank (1С keeps «0» and empty dates in them)
    for name, area in blank["names"].items():
        if area[0] >= 0 and area[1] >= 0 and not name.startswith(KEEP):
            text = (blank["rows"].get(area[1]) or {"cells": {}})["cells"].get(area[0], [""])[0]
            if text.strip() in PLACEHOLDERS:
                at[(area[1], area[0])] = ""
    for name, value in values.items():
        area = blank["names"].get(name)
        if area and area[0] >= 0 and value not in (None, ""):
            at[(area[1], area[0])] = value
    spans, covered = {}, set()
    # 1С keeps stale merges that overlap the real ones: the first one wins, an overlapping one is dropped, and a merge
    # never swallows the first cell of a named value area
    anchors = {(a[1], a[0]) for n, a in blank["names"].items() if a[0] >= 0 and a[1] >= 0}
    taken = set()
    for c1, r1, c2, r2 in blank["merges"]:
        if c1 < 0 or r1 < 0:
            continue
        area = {(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}
        if area & taken or (area - {(r1, c1)}) & anchors:
            continue
        taken |= area
        spans[(r1, c1)] = (c2 - c1 + 1, r2 - r1 + 1)
        covered |= area - {(r1, c1)}
    last_col, last = _print_area(blank)
    ncols = last_col + 1
    widths = blank["columns"][:ncols]
    out = [f'<table class="hf-blank" style="width:{int(sum(widths) * PX)}px">',
           "<colgroup>" + "".join(f'<col style="width:{int(w * PX)}px">' for w in widths) + "</colgroup>"]
    for r in range(last + 1):
        row = blank["rows"].get(r) or {"h": 0, "cells": {}}
        height = max(int(row["h"] * 0.5), 14) if row["h"] else 14
        out.append(f'<tr style="height:{height}px">')
        for c in range(ncols):
            if (r, c) in covered:
                continue
            text, fmt = row["cells"].get(c, ["", 0])
            value_cell = (r, c) in at
            if value_cell:
                text = str(at[(r, c)])
            elif text.strip() in PLACEHOLDERS:
                text = ""
            colspan, rowspan = spans.get((r, c), (1, 1))
            if (r, c) not in spans and text.strip() and (blank["formats"].get(fmt) or {}).get("wrap") == "3":
                # 1С lets a text run over the empty cells to its right (no text, no merge, no left border)
                k = c + 1
                while k < ncols and (r, k) not in covered and (r, k) not in spans and not row["cells"].get(k, [""])[0].strip() \
                        and (r, k) not in at and not ((blank["formats"].get(row["cells"].get(k, ["", 0])[1]) or {}).get("b") or [None])[0]:
                    covered.add((r, k))
                    k += 1
                colspan = k - c
            colspan = min(colspan, ncols - c)
            rowspan = min(rowspan, last - r + 1)
            attrs = (f' colspan="{colspan}"' if colspan > 1 else "") + (f' rowspan="{rowspan}"' if rowspan > 1 else "")
            # a cell without a format of its own has the default font of 1С blanks (Arial 8)
            style = _style(blank, fmt) if fmt else "font-size:8pt;white-space:pre;overflow:visible"
            if value_cell and text:
                # a value stays on one line: a long one gets a smaller font to fit its cell
                width = sum(blank["columns"][c:c + colspan]) * PX - 4
                pt = 8.0
                m = re.search(r"font-size:([\d.]+)pt", style)
                if m:
                    pt = float(m.group(1))
                need = len(text) * pt * 0.62
                if need > width > 0:
                    pt = max(5.5, round(pt * width / need, 1))
                style = re.sub(r"font-size:[\d.]+pt", "", style).replace("white-space:pre-wrap", "")
                if re.fullmatch(r"\(?-?[\d  ]+(,\d+)?\)?", text.strip()) and len(text.strip()) > 2:
                    style = re.sub(r"text-align:\w+", "text-align:right", style)  # a sum stands to the right
                style += f";font-size:{pt}pt;white-space:nowrap;overflow:hidden"
            out.append(f'<td{attrs} style="{style}">{escape_html(text)}</td>')
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


CSS = """
.hf-blank{border-collapse:collapse;table-layout:fixed;font-family:Arial,"Helvetica Neue",sans-serif;color:#000;background:#fff}
.hf-blank td{padding:1px 2px;line-height:1.15;word-wrap:break-word}
.hf-blank-page{background:#fff;padding:18px;display:block;page-break-after:always;break-after:page}
.hf-blank-page:last-child{page-break-after:auto;break-after:auto}
@media print{.hf-blank-page{padding:0}}
"""


# ---------------------------------------------------------------- the multi-row tables of a blank

TABLE = re.compile(r"^(T\d+)R0*1(G.*)$")


def table_band(blank, prefix):
    """(first row, last row) of the template rows of the table `prefix` («T1»): the rows of its «…R000001G…» cells."""
    rows = [a[1] for n, a in blank["names"].items() if n.startswith(prefix + "R000001") and a[1] >= 0]
    rows += [a[3] for n, a in blank["names"].items() if n.startswith(prefix + "R000001") and a[3] >= 0]
    return (min(rows), max(rows)) if rows else None


def expand(blank, tables):
    """The blank with its tables grown to the rows of the data: `tables` {prefix: [{"G5": value, …} …]}; the template
    band of a table is repeated for every row, its named cells become «T1R000002G5»…, the rows below move down."""
    import copy

    out = copy.deepcopy(blank)
    for prefix, data in sorted(tables.items(), key=lambda kv: -(table_band(out, kv[0]) or (0, 0))[0]):
        band = table_band(out, prefix)
        if not band or len(data) <= 1:
            continue
        first, last = band
        height = last - first + 1
        extra = (len(data) - 1) * height
        rows = {}
        for r, row in out["rows"].items():
            rows[r + extra if r > last else r] = row
        for k in range(1, len(data)):
            for r in range(first, last + 1):
                if r in out["rows"]:
                    row = copy.deepcopy(out["rows"][r])
                    for cell in row["cells"].values():  # the number of the row («1» on the template)
                        if cell[0].strip() == "1":
                            cell[0] = str(k + 1)
                    rows[r + k * height] = row
        out["rows"] = rows
        merges = []
        for c1, r1, c2, r2 in out["merges"]:
            if r1 > last:
                merges.append([c1, r1 + extra, c2, r2 + extra])
            else:
                merges.append([c1, r1, c2, r2])
                if first <= r1 <= last:
                    for k in range(1, len(data)):
                        merges.append([c1, r1 + k * height, c2, r2 + k * height])
        out["merges"] = merges
        names = {}
        for n, (c1, r1, c2, r2) in out["names"].items():
            shift = extra if r1 > last else 0
            names[n] = [c1, r1 + shift if r1 >= 0 else r1, c2, r2 + shift if r2 >= 0 else r2]
            m = TABLE.match(n)
            if m and m.group(1) == prefix:
                for k in range(1, len(data)):
                    names[f"{prefix}R{k + 1:06d}{m.group(2)}"] = [c1, r1 + k * height, c2, r2 + k * height]
        for n, a in list(names.items()):  # the print area grows with the table
            if n.startswith("ОбластьПечати") and a[3] >= last:
                a[3] += extra
        out["names"] = names
    return out


def table_values(tables):
    """{«T1R000002G5»: value…} of the rows of the tables."""
    values = {}
    for prefix, data in tables.items():
        for n, row in enumerate(data, 1):
            for suffix, value in row.items():
                values[f"{prefix}R{n:06d}{suffix}"] = value
    return values


# ---------------------------------------------------------------- the texts of a blank fitted to the page

def _text_px(text, font):
    pt = 7 if font == 1 else 8
    return len(text) * pt * 0.8  # a bold text of 1С blanks is wide: wrap rather than run off the page


def fit(blank):
    """The texts of the blank fitted as 1С prints them: a text that does not fit its cell runs over the empty cells to
    its right — here an explicit merge up to the next text or the edge of the page, the text wrapped in it — and a text
    whose longest word is wider than its cell does not wrap (no letter-by-letter column)."""
    last_col, _last_row = _print_area(blank)
    widths = blank["columns"]
    merges = [list(m_) for m_ in blank["merges"]]
    merged = {}
    for c1, r1, c2, r2 in merges:
        if c1 >= 0 and r1 >= 0:
            merged[(r1, c1)] = c2
            for r in range(r1, r2 + 1):
                for col in range(c1, c2 + 1):
                    if (r, col) != (r1, c1):
                        merged.setdefault((r, col), -1)
    formats = dict(blank["formats"])
    rows = {}
    extra = max(formats) + 1 if formats else 1
    variants = {}

    def variant(fmt, wrap):
        nonlocal extra
        key = (fmt, wrap)
        if key not in variants:
            formats[extra] = {**(formats.get(fmt) or {}), "wrap": wrap}
            variants[key] = extra
            extra += 1
        return variants[key]

    def px(c1, c2):
        return sum(widths[c1:min(c2, last_col) + 1]) * PX

    for r, row in blank["rows"].items():
        cells = dict(row["cells"])
        for col, (text, fmt) in sorted(row["cells"].items()):
            if not text.strip() or merged.get((r, col)) == -1 or col > last_col:
                continue
            f = formats.get(fmt) or {}
            longest = max((len(w) for w in text.split()), default=0)
            if (r, col) in merged:
                width = px(col, merged[(r, col)])
                if f.get("wrap") != "3" and _text_px(max(text.split("\n"), key=len), f.get("font")) > width + 4:
                    fmt = variant(fmt, "3")
                    f = formats[fmt]
                    cells[col] = [text, fmt]
            else:
                width = px(col, col)
                need = _text_px(max(text.split("\n"), key=len), f.get("font")) if f.get("wrap") != "3" else longest * 6
                if need > width + 4:
                    end = col + 1
                    while end <= last_col and not row["cells"].get(end, [""])[0].strip() and (r, end) not in merged:
                        end += 1
                    if end - 1 > col:
                        merges.append([col, r, end - 1, r])
                        for k in range(col + 1, end):
                            merged[(r, k)] = -1
                        merged[(r, col)] = end - 1
                        width = px(col, end - 1)
                        if f.get("wrap") != "3":
                            fmt = variant(fmt, "3")
                            f = formats[fmt]
                            cells[col] = [text, fmt]
            if f.get("wrap") == "3" and longest * 6 > width:
                cells[col] = [text, variant(fmt, None)]
        rows[r] = {"h": row["h"], "cells": cells}
    return {**blank, "rows": rows, "formats": formats, "merges": merges}
