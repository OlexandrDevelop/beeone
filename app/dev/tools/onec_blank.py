"""The blanks of the regulated reports from the user's 1С configuration (2026-11-24: «хіба податкова декларація так
виглядає?» — a report prints on its approved blank, as in 1С).

A form of a 1С regulated report («ФормаОтчетаYYYY») keeps the blank as a spreadsheet document inside the form file of
the unpacked configuration; its value cells are named by the fields of the XML of ДПС (R11GA — line 1.1 column A, HNAME —
the payer…). This tool turns every spreadsheet of the form into a JSON blank of beeone_app/tax_reporting/blanks:

    python3 dev/tools/onec_blank.py <form file> <out.json> [--sheet N]

{"columns": [width…], "rows": {row: {"h": height, "cells": {col: [text, format]}}}, "merges": [[c1, r1, c2, r2]…],
 "names": {name: [c1, r1, c2, r2]}, "formats": {id: {...}}, "fonts": [[bold, size, family]…]}
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from onec_brackets import parse  # noqa: E402


def sheets(tree):
    """Every spreadsheet document in the tree (a list «8, 1, 9, [languages] …» with rows)."""
    out = []

    def walk(t):
        if isinstance(t, list):
            if len(t) > 20 and t[0] == "8" and isinstance(t[3], list) and "uk" in t[3]:
                out.append(t)
                return
            for x in t:
                walk(x)

    walk(tree)
    return out


def _fmt(f):
    mask, vals, k, d = int(f[0]), f[1:], 0, {}
    for b in range(40):
        if mask >> b & 1:
            d[b] = vals[k] if k < len(vals) else None
            k += 1
    return d


def _text(cell):
    if len(cell) > 2:
        x = cell[2]
        if cell[0] == "16" and isinstance(x, list):
            texts = {y[0]: y[1] for y in x[2:] if isinstance(y, list) and len(y) == 2}
            return texts.get("uk") or texts.get("ru") or ""
        if cell[0] == "2" and isinstance(x, list):
            return x[1] if len(x) > 1 and isinstance(x[1], str) else ""
    return ""


def blank(m):
    fonts = []
    for x in m[5][2:]:
        if isinstance(x, list) and x and x[0] == "4":
            fonts.append([int(x[3]), int(x[4]), x[6]])
    i = 15
    nrows, i = int(m[i]), i + 1
    rows = {}
    for _ in range(nrows):
        r, fmt, nc = int(m[i]), int(m[i + 1]), int(m[i + 2])
        i += 3
        cells = {}
        for _ in range(nc):
            c, cell = int(m[i]), m[i + 1]
            i += 2
            cells[c] = [_text(cell), int(cell[1]) if len(cell) > 1 and isinstance(cell[1], str) and cell[1].lstrip("-").isdigit() else 0]
        rows[r] = {"f": fmt, "cells": cells}
    tail = m[i:]
    cols = tail[0]
    count = int(cols[3])
    colfmt = {int(cols[4 + 2 * k]): int(cols[5 + 2 * k]) for k in range(count)}
    merges, names = [], {}
    for x in tail[1:]:
        if isinstance(x, list) and x and isinstance(x[0], str) and x[0].isdigit() and len(x) > 1 and all(isinstance(y, list) and len(y) == 5 for y in x[1:]):
            if len(x) - 1 > len(merges):  # the list of the merges, not the print area «1, [-1, 80, -1, 80]»
                merges = [[int(v) for v in y[:4]] for y in x[1:]]
        elif isinstance(x, list) and len(x) > 2 and isinstance(x[1], str) and not x[1].isdigit() and isinstance(x[2], list):
            for k in range(1, len(x) - 1, 2):
                spec = x[k + 1][1] if isinstance(x[k + 1], list) and len(x[k + 1]) > 1 else None
                if isinstance(spec, list) and len(spec) >= 5:
                    names[x[k]] = [int(spec[1]), int(spec[2]), int(spec[3]), int(spec[4])]
            break
    # the formats: «N, [mask, …] × N» at the end
    need = max([c[1] for r in rows.values() for c in r["cells"].values()] + [r["f"] for r in rows.values()]
               + list(colfmt.values()) + [1])
    formats = []
    for j in range(len(tail)):
        x = tail[j]
        if isinstance(x, str) and x.isdigit() and int(x) >= need:
            block = tail[j + 1:j + 1 + int(x)]
            if len(block) == int(x) and all(isinstance(y, list) and y and isinstance(y[0], str) and y[0].isdigit() for y in block):
                formats = [_fmt(y) for y in block]
                break
    default_width = int(_fmt(m[4]).get(7) or 72)

    def width(c):
        f = colfmt.get(c)
        return int(formats[f - 1].get(7) or default_width) if f and f <= len(formats) else default_width

    used = max([c for r in rows.values() for c in r["cells"]] + [c2 for c1, r1, c2, r2 in merges] + [0])
    norm = {}
    for k, f in enumerate(formats, 1):
        norm[k] = {
            "font": int(f[0]) if f.get(0) not in (None, "") else None,
            "b": [f.get(b) for b in (1, 2, 3, 4)],
            "h": f.get(6), "w": f.get(7), "ha": f.get(8), "va": f.get(9), "wrap": f.get(14),
        }
    out_rows = {}
    for r, row in rows.items():
        h = formats[row["f"] - 1].get(6) if 0 < row["f"] <= len(formats) else None
        out_rows[r] = {"h": int(h) if h and h.lstrip("-").isdigit() else 0, "cells": row["cells"]}
    # the other column sets of the sheet (1С: a row may have its own grid of columns) and the rows that use them:
    # «N columns, 0, uuid, pairs (column, format)…» × count, then «count, (row, set)…»
    column_sets, row_sets = [], {}
    try:
        count = int(tail[2])
        for k in range(count):
            spec = tail[3 + k]
            fmts = {int(spec[4 + 2 * j]): int(spec[5 + 2 * j]) for j in range(int(spec[3]))}
            column_sets.append([int(formats[fmts[c] - 1].get(7) or default_width) if fmts.get(c) and fmts[c] <= len(formats)
                                else default_width for c in range(int(spec[0]))])
        pairs = int(tail[3 + count])
        for j in range(pairs):
            row_sets[int(tail[4 + count + 2 * j])] = int(tail[5 + count + 2 * j])
    except (ValueError, IndexError, TypeError):
        column_sets, row_sets = [], {}
    return {"columns": [width(c) for c in range(used + 1)], "rows": out_rows, "merges": merges, "names": names,
            "formats": norm, "fonts": fonts, "column_sets": column_sets, "row_sets": row_sets}


def _main():
    src, dst = sys.argv[1], sys.argv[2]
    which = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[3] == "--sheet" else 0
    tree = parse(open(src, encoding="utf-8-sig", errors="replace").read().replace("\x00", ""))
    found = sheets(tree)
    print(len(found), "sheets:", [len(s) for s in found])
    data = blank(found[which])
    json.dump(data, open(dst, "w"), ensure_ascii=False)
    print(dst, len(data["rows"]), "rows", len(data["names"]), "names", len(data["formats"]), "formats")


# ---------------------------------------------------------------- all the kinds of HiveFirm at once

# kind of HiveFirm -> (the 1С report, its form): the latest form of the report in the configuration
SOURCES = {
    "vat_return": ("РегламентированныйОтчетДекларацияНДС", "ФормаОтчета2024"),
    "profit_return": ("РегламентированныйОтчетДекларацияОПрибыли", "ФормаОтчета2024Кв2"),
    "ep_llc": ("РегламентированныйОтчетРасчетЕдиногоНалога", "ФормаОтчета2023"),
    "ep_fop": ("РегламентированныйОтчетРасчетЕдиногоНалогаФизЛиц", "ФормаОтчета2023"),
    "tax_calc_pit": ("РегламентированныйОтчетРасчетДоходовИЕСВФизЛиц", "ФормаОтчета2023"),
    "fin_f1": ("РегламентированныйОтчетБаланс", "ФормаОтчета2024"),
    "fin_f2": ("РегламентированныйОтчетФинансовыйРезультат", "ФормаОтчета2014Кв2"),
    "fin_small": ("РегламентированныйОтчетБалансМП", "ФормаОтчета2021Кв3"),
    "fin_micro": ("РегламентированныйОтчетБалансМПС", "ФормаОтчета2021Кв3"),
    "fin_cash_flow": ("РегламентированныйОтчетДвижениеДенежныхСредств", "ФормаОтчета2013ПрямойМетод"),
    "fin_equity": ("РегламентированныйОтчетОСобственномКапитале", "ФормаОтчета2013"),
    "fin_notes": ("РегламентированныйОтчетФорма5", "ФормаОтчета2021"),
    "excise_return": ("РегламентированныйОтчетДекларацияАкцизногоНалога", "ФормаОтчета2023"),
    "hire_notice": ("РегламентированныйОтчетУведомлениеОПриемеРаботника", "ФормаОтчета2024"),
    "stat_labour": ("РегламентированныйОтчетПоТруду", "ФормаОтчета2024Кв"),
    "stat_vacancies": ("РегламентированныйОтчет3ПН", "ФормаОтчета2022"),
    "stat_disabled": ("РегламентированныйОтчет10ПИ", "ФормаОтчета2020"),
    "stat_services": ("РегламентированныйОтчетОбОбъемахРеализованныхУслуг", "ФормаОтчета2023Кв"),
}
PAGE = None


def _form_file(out_dir, report, form):
    import glob
    import re

    for path in glob.glob(os.path.join(out_dir, "*")):
        if os.path.isdir(path) or "." in os.path.basename(path):
            continue
        head = open(path, "rb").read(600).decode("utf-8", "ignore").replace("\x00", "")
        if f'"{report}"' not in head:
            continue
        tail = open(path, "rb").read().decode("utf-8", "ignore").replace("\x00", "")
        m = re.search(r"a3b368c0-29e2-11d6-a3c7-0050bae0a776,\d+,([^}]*)\}", tail)
        for uuid in (m.group(1).split(",") if m else []):
            uuid = uuid.strip()
            fp = os.path.join(out_dir, uuid)
            if os.path.exists(fp) and f'"{form}"' in open(fp, "rb").read(400).decode("utf-8", "ignore").replace("\x00", ""):
                return os.path.join(out_dir, uuid + ".0", "form")
    return None


def page_titles(text):
    import re

    return re.findall(r'\{4,\s*\{1,2,\s*\{"ru","[^"]*"\},\s*\{"uk","([^"]*)"\}\s*\},\s*\{8,0,', text)


def extract_all(out_dir, dest, only=None):
    for kind, (report, form) in SOURCES.items():
        if only and kind not in only:
            continue
        path = _form_file(out_dir, report, form)
        if not path:
            print("NOT FOUND", kind, report, form)
            continue
        text = open(path, encoding="utf-8-sig", errors="replace").read().replace("\x00", "")
        found = sheets(parse(text))
        titles = page_titles(text)
        result = []
        for n, sheet in enumerate(found):
            title = titles[n] if len(titles) == len(found) else f"Аркуш {n + 1}"
            if "Службов" in title or "Слу­жбов" in title:
                continue
            try:
                data = blank(sheet)
                # «УВАГА!!! Службові дані» — a sheet of 1С for the XML, not a page of the form
                if any("Службові дані" in x[0] for r in data["rows"].values() for x in r["cells"].values()):
                    continue
                result.append({"title": title, **data})
            except Exception as e:  # a sheet of the form that is not a blank (a list, a setting)
                print("  skip sheet", n, title, repr(e)[:80])
        json.dump({"source": f"{report}.{form}", "sheets": result}, open(os.path.join(dest, f"{kind}.json"), "w"),
                  ensure_ascii=False)
        print(kind, form, [(s["title"], len(s["rows"]), len(s["names"])) for s in result])


if __name__ == "__main__":
    if sys.argv[1] == "--all":  # python3 dev/tools/onec_blank.py --all <unpacked configuration out> <blanks dir>
        extract_all(sys.argv[2], sys.argv[3], sys.argv[4].split(",") if len(sys.argv) > 4 else None)
    else:
        _main()
