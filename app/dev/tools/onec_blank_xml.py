"""A blank of a regulated report from a 1С spreadsheet template in the XML format of the configuration dump
(`Templates/<ФормаОтчетаYYYY…>/Ext/Template.xml`, http://v8.1c.ru/8.2/data/spreadsheet) — the same JSON as
dev/tools/onec_blank.py makes from the internal format (beeone_app/tax_reporting/blanks/<kind>.json):

    python3 dev/tools/onec_blank_xml.py <Template.xml> <out.json> [--title "Аркуш 1"] [--source "…"] [--append]

`--append` adds the sheet to the sheets of an existing JSON. The codes of the formats are the ones of the internal format
that blanks/render.py reads: horizontal 0 left / 2 right / 6 center / 4 justify, vertical 0 top / 8 bottom / 24 middle,
wrap 3, the border kinds 0 thin / 3 thick; a font is [bold, size code (0 — 8 pt, 1 — 7 pt, 2 — 10 pt), family].
"""

import argparse
import json
import os
import xml.etree.ElementTree as ET

NS = {"d": "http://v8.1c.ru/8.2/data/spreadsheet", "v8": "http://v8.1c.ru/8.1/data/core"}
HALIGN = {"Left": "0", "Right": "2", "Center": "6", "Justify": "4"}
VALIGN = {"Top": "0", "Bottom": "8", "Center": "24"}


def _text(node, tag):
    found = node.find(f"d:{tag}", NS)
    return found.text if found is not None else None


def _uk(tl):
    if tl is None:
        return ""
    items = {(i.findtext("v8:lang", namespaces=NS) or ""): (i.findtext("v8:content", namespaces=NS) or "")
             for i in tl.findall("v8:item", NS)}
    return items.get("uk") or items.get("ru") or next(iter(items.values()), "")


def convert(path, title="Аркуш 1"):
    root = ET.parse(path).getroot()
    lines = [int(line.get("width") or 1) for line in root.findall("d:line", NS)]
    fonts = []
    for font in root.findall("d:font", NS):
        height = float(font.get("height") or 8)
        size = 2 if height >= 10 else 1 if height <= 7 else 0
        fonts.append([1 if font.get("bold") == "true" else 0, size, font.get("faceName") or "Arial"])

    def kind(index):
        if index is None:
            return None
        index = int(index)
        return "3" if index < len(lines) and lines[index] >= 2 else "0"

    raw = root.findall("d:format", NS)
    formats, heights, widths = {}, {}, {}
    for number, f in enumerate(raw, start=1):
        border = _text(f, "border")
        sides = [_text(f, f"{s}Border") or border for s in ("left", "top", "right", "bottom")]
        placement = _text(f, "textPlacement")
        formats[number] = {
            "font": int(_text(f, "font")) if _text(f, "font") is not None else None,
            "b": [kind(s) for s in sides],
            "h": _text(f, "height"), "w": _text(f, "width"),
            "ha": HALIGN.get(_text(f, "horizontalAlignment")), "va": VALIGN.get(_text(f, "verticalAlignment")),
            "wrap": "3" if placement == "Wrap" else ("0" if placement == "Cut" else None),
        }
        heights[number] = float(_text(f, "height") or 0)
        widths[number] = float(_text(f, "width") or 0)

    columns_node = root.find("d:columns", NS)
    size = int(_text(columns_node, "size") or 0)
    default_width = 16
    columns = [default_width] * size
    for item in columns_node.findall("d:columnsItem", NS):
        index = int(_text(item, "index"))
        fmt = item.find("d:column/d:formatIndex", NS)
        if fmt is not None and index < size:
            columns[index] = int(widths.get(int(fmt.text)) or default_width)

    rows = {}
    for item in root.findall("d:rowsItem", NS):
        index = int(_text(item, "index"))
        row = item.find("d:row", NS)
        fmt = row.find("d:formatIndex", NS) if row is not None else None
        cells, col = {}, -1
        for c in row.findall("d:c", NS) if row is not None else []:
            i = c.find("d:i", NS)
            col = int(i.text) if i is not None else col + 1
            inner = c.find("d:c", NS)
            if inner is None:
                continue
            f = inner.find("d:f", NS)
            cells[str(col)] = [_uk(inner.find("d:tl", NS)), int(f.text) if f is not None else 0]
        rows[str(index)] = {"h": int(heights.get(int(fmt.text), 0)) if fmt is not None else 0, "cells": cells}

    merges = []
    for m in root.findall("d:merge", NS):
        r, c = int(_text(m, "r")), int(_text(m, "c"))
        merges.append([c, r, c + int(_text(m, "w") or 0), r + int(_text(m, "h") or 0)])

    names = {}
    for item in root.findall("d:namedItem", NS):
        area = item.find("d:area", NS)
        if area is None:
            continue
        get = lambda tag: int(_text(area, tag)) if _text(area, tag) is not None else -1  # noqa: E731
        names[_text(item, "name")] = [get("beginColumn"), get("beginRow"), get("endColumn"), get("endRow")]

    return {"title": title, "columns": columns, "rows": rows, "merges": merges, "names": names,
            "formats": {str(k): v for k, v in formats.items()}, "fonts": fonts}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("template")
    parser.add_argument("out")
    parser.add_argument("--title", default="Аркуш 1")
    parser.add_argument("--source", default="")
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args()
    sheet = convert(args.template, args.title)
    data = {"source": args.source, "sheets": []}
    if args.append and os.path.exists(args.out):
        with open(args.out, encoding="utf-8") as f:
            data = json.load(f)
    data["sheets"].append(sheet)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    print(args.out, len(sheet["rows"]), "rows", len(sheet["names"]), "names")


if __name__ == "__main__":
    main()
