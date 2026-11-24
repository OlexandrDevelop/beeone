# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A regulated report on its approved blank (2026-11-24: «хіба податкова декларація так виглядає?»).

The blanks are the spreadsheets of the forms of the user's 1С (dev/tools/onec_blank.py → blanks/*.json): the grid of the
columns, the cells with the texts of the form, the merges, the borders, the fonts and the named value cells — the names
are the fields of the XML of ДПС (R11GA, HNAME…). `html(blank, values)` draws the blank with the values in their cells.
"""

import json
import os
from functools import lru_cache

from frappe.utils import escape_html

HERE = os.path.dirname(__file__)
PX = 0.86  # a unit of the 1С column width in pixels: the 809 units of the VAT blank are the width of A4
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
    for c1, r1, c2, r2 in blank["merges"]:
        if c1 < 0 or r1 < 0:
            continue
        spans[(r1, c1)] = (c2 - c1 + 1, r2 - r1 + 1)
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                if (r, c) != (r1, c1):
                    covered.add((r, c))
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
            if (r, c) in at:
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
            style = _style(blank, fmt) if fmt else ""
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
