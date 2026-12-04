# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Shared helpers of the blanks of the financial statements (Ф1, Ф2, Ф3, Ф4, Ф5 — the forms of 1С,
tax_reporting/blanks/fin_*.json): the visible cell of a line, the amounts in the unit of the form, the header of the
organization (the codes, the report date, the head and the chief accountant) and the corrections of the blank sheet
for the screen and the paper (the print area of the sheets of Ф5, a label right-aligned on its own cell, the merges of
1С that overlap)."""

import copy
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt, formatdate, getdate

from beeone_app.tax_reporting.blanks import render

MONTHS_GENITIVE = ("січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня",
                   "листопада", "грудня")
# the organizational and legal form by the beginning of the full name (КОПФГ, ДК 002:2004)
LEGAL_FORMS = (
    ("ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ", "Товариство з обмеженою відповідальністю", "240"),
    ("ТОВАРИСТВО З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ", "Товариство з додатковою відповідальністю", "250"),
    ("ПРИВАТНЕ АКЦІОНЕРНЕ ТОВАРИСТВО", "Приватне акціонерне товариство", "232"),
    ("ПУБЛІЧНЕ АКЦІОНЕРНЕ ТОВАРИСТВО", "Публічне акціонерне товариство", "231"),
    ("АКЦІОНЕРНЕ ТОВАРИСТВО", "Акціонерне товариство", "230"),
    ("ПРИВАТНЕ ПІДПРИЄМСТВО", "Приватне підприємство", "120"),
    ("ДЕРЖАВНЕ ПІДПРИЄМСТВО", "Державне підприємство", "145"),
    ("КОМУНАЛЬНЕ ПІДПРИЄМСТВО", "Комунальне підприємство", "150"),
    ("ФЕРМЕРСЬКЕ ГОСПОДАРСТВО", "Фермерське господарство", "135"),
    ("ВИРОБНИЧИЙ КООПЕРАТИВ", "Виробничий кооператив", "310"),
)


# ---------------------------------------------------------------- the sheet


def prepare(sheet):
    """A copy of the blank sheet fit for the paper: the print area of every sheet, the overlapping merges of 1С resolved,
    a right-aligned label that 1С lets run to the left given the empty cells on its left."""
    sheet = copy.deepcopy(sheet)
    names = sheet["names"]
    # Ф5 names its print area «ПечатьПоВысоте» (sometimes the rows in the reverse order)
    if "ОбластьПечатиПоВысоте" not in names and "ОбластьПечати" not in names and names.get("ПечатьПоВысоте"):
        a = names["ПечатьПоВысоте"]
        top, bottom = sorted((a[1], a[3]))
        names["ОбластьПечатиПоВысоте"] = [-1, top, -1, bottom]
    if "ОбластьПечатиПоВысоте" in names:
        top, bottom = names["ОбластьПечатиПоВысоте"][1], names["ОбластьПечатиПоВысоте"][3]
        sheet["rows"] = {r: row for r, row in sheet["rows"].items() if r <= bottom}
    _column_set(sheet)
    _resolve_merges(sheet)
    _value_areas(sheet)
    _code_column(sheet)
    _drop_repeats(sheet)
    _wrap_boxes(sheet)
    _run_labels_left(sheet)
    return sheet


def _wrap_boxes(sheet):
    """A centered label in a bordered box (the heads of the columns) wraps inside its box: 1С draws it in the box, on
    the screen a long one would run over the boxes beside it."""
    formats = sheet["formats"]
    wrapped = {}
    spans = {(m[1], m[0]): m[2] - m[0] + 1 for m in sheet["merges"] if m[0] >= 0 and m[1] >= 0}
    for r, row in sheet["rows"].items():
        for c, (text, fmt) in list(row["cells"].items()):
            f = formats.get(fmt) or {}
            if not text.strip() or f.get("wrap") == "3" or f.get("ha") != "6":
                continue
            boxed = any(b is not None for b in f.get("b") or [])
            # a centered label wider than its place (about 5 px a character at 8 pt)
            width = sum(sheet["columns"][c:c + spans.get((r, c), 1)]) * render.PX
            if not boxed and max(len(line) for line in text.split("\n")) * 5 <= width:
                continue
            if fmt not in wrapped:
                new = max(formats) + 1
                formats[new] = {**f, "wrap": "3"}
                wrapped[fmt] = new
            row["cells"][c] = [text, wrapped[fmt]]
    _hyphens(sheet)


def _hyphens(sheet):
    """A wrapped label with a word wider than its cell («Нерозподі-лений») breaks after the hyphen the form puts in it
    (the renderer does not wrap a text whose longest word is wider than its cell)."""
    import re

    spans = {(m[1], m[0]): m[2] - m[0] + 1 for m in sheet["merges"] if m[0] >= 0 and m[1] >= 0}
    for r, row in sheet["rows"].items():
        for c, (text, fmt) in list(row["cells"].items()):
            f = sheet["formats"].get(fmt) or {}
            if f.get("wrap") != "3" or "-" not in text:
                continue
            width = sum(sheet["columns"][c:c + spans.get((r, c), 1)]) * render.PX
            if max((len(w) for w in text.split()), default=0) * 6 > width:
                row["cells"][c] = [re.sub(r"(?<=\w)-(?=\w)", "-\n", text), fmt]


def _column_set(sheet):
    """The widths of the columns: a sheet of 1С may give its rows other grids of columns (the section V of Ф5 lies
    wholly on its own set) — the table takes the set most of its rows use."""
    sets, rows_of = sheet.get("column_sets") or [], {int(r): int(s) for r, s in (sheet.get("row_sets") or {}).items()}
    if not sets or not rows_of:
        return
    counts = {}
    for r in sheet["rows"]:
        counts[rows_of.get(r, -1)] = counts.get(rows_of.get(r, -1), 0) + 1
    best = max(counts, key=counts.get)
    if best >= 0 and best < len(sets):
        widths = list(sets[best])
        need = len(sheet["columns"])
        sheet["columns"] = (widths + sheet["columns"][len(widths):])[:max(need, len(widths))]


def _covered(sheet):
    out = set()
    for m in sheet["merges"]:
        if m[0] >= 0 and m[1] >= 0:
            out |= _cells_of(m)
    return out


def _code_column(sheet):
    """The codes of the lines sit in the band «КодСтроки» of two columns that 1С does not merge on every row: a code
    gets the whole band (else it is drawn half in, crossed by the border of the second column)."""
    band = sheet["names"].get("КодСтроки")
    if not band or band[0] < 0 or band[2] <= band[0]:
        return
    c1, c2 = band[0], band[2]
    covered = _covered(sheet)
    for r, row in sheet["rows"].items():
        text, _fmt = row["cells"].get(c1, ["", 0])
        if not text.strip() or (r, c1) in covered:
            continue
        if all(not row["cells"].get(c, ["", 0])[0].strip() and (r, c) not in covered for c in range(c1 + 1, c2 + 1)):
            sheet["merges"].append([c1, r, c2, r])


def _drop_repeats(sheet):
    """1С keeps some labels twice side by side (a hidden copy); one is drawn."""
    for row in sheet["rows"].values():
        cells = row["cells"]
        texts = [(c, cells[c][0].strip()) for c in sorted(cells) if cells[c][0].strip()]
        for (c, text), (_next, following) in zip(texts, texts[1:]):
            if text == following:
                cells[c] = ["", cells[c][1]]


def _value_areas(sheet):
    """A value cell is its whole named area: 1С splits some of them into smaller merges (a box of the amount and an
    empty box beside it), the value would sit in a part of its place."""
    for name, (c1, r1, c2, r2) in sheet["names"].items():
        if c1 < 0 or r1 < 0 or (c1 == c2 and r1 == r2) or name.startswith(("Штампик", "Область", "Печать", "предупр",
                                                                               "Предупр")):
            continue
        area = _cells_of([c1, r1, c2, r2])
        inside = [m for m in sheet["merges"] if m[0] >= 0 and m[1] >= 0 and _cells_of(m) <= area]
        crossing = [m for m in sheet["merges"] if m[0] >= 0 and m[1] >= 0 and _cells_of(m) & area and m not in inside]
        if crossing or any(_cells_of([a[0], a[1], a[2], a[3]]) & area for n, a in sheet["names"].items()
                           if n != name and a[0] >= 0 and a[1] >= 0 and (a[1], a[0]) != (r1, c1)
                           and (a[1], a[0]) in area):
            continue  # another value or a label inside: keep the layout of 1С
        sheet["merges"] = [m for m in sheet["merges"] if m not in inside] + [[c1, r1, c2, r2]]


def _cells_of(merge):
    c1, r1, c2, r2 = merge
    return {(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}


def _named_starts(sheet):
    return {(a[1], a[0]) for a in sheet["names"].values() if a[0] >= 0 and a[1] >= 0}


def _resolve_merges(sheet):
    """1С keeps some merges that overlap (a label over a value cell): the later one over a named cell trims the earlier
    one, a later one without a value is dropped."""
    named = _named_starts(sheet)
    kept = []
    for merge in sheet["merges"]:
        if merge[0] < 0 or merge[1] < 0:
            kept.append(merge)
            continue
        cells = _cells_of(merge)
        # a merge that swallows a value cell of its own (the day box in the merge of the month) is a leftover of 1С
        if any(start in cells and start != (merge[1], merge[0]) for start in named):
            continue
        clash = [m for m in kept if m[0] >= 0 and m[1] >= 0 and _cells_of(m) & cells]
        if not clash:
            kept.append(merge)
            continue
        if (merge[1], merge[0]) in named:
            for m in clash:
                if m[1] == merge[1] and m[3] == merge[3] and m[0] < merge[0]:
                    m[2] = merge[0] - 1
            if not [m for m in kept if m[0] >= 0 and _cells_of(m) & cells]:
                kept.append(merge)
    sheet["merges"] = [m for m in kept if m[2] >= m[0]]


def _run_labels_left(sheet):
    """A right-aligned text without wrap on its own cell runs over the empty cells on its left (as 1С draws it) — on the
    screen it would run to the right, over the cells of the values."""
    formats = sheet["formats"]
    covered = set()
    for m in sheet["merges"]:
        if m[0] >= 0 and m[1] >= 0:
            covered |= _cells_of(m)
    named = _named_starts(sheet)
    for r, row in sheet["rows"].items():
        cells = row["cells"]
        for c in sorted(cells):
            text, fmt = cells[c]
            f = formats.get(fmt) or {}
            if not text.strip() or f.get("ha") != "2" or f.get("wrap") == "3" or (r, c) in covered:
                continue
            start = c
            while start - 1 >= 0 and (r, start - 1) not in covered and (r, start - 1) not in named:
                left_text, left_fmt = cells.get(start - 1, ["", 0])
                borders = (formats.get(left_fmt) or {}).get("b") or [None] * 4
                if left_text.strip() or any(b is not None for b in borders):
                    break
                start -= 1
            if start < c:
                cells[start] = [text, fmt]
                cells[c] = ["", 0]
                sheet["merges"].append([start, r, c, r])
                covered |= _cells_of([start, r, c, r])


def visible(sheet, *names):
    """The first of the names whose cell lies in the print area (1С keeps service columns with the same codes out of it)."""
    last_col, _last_row = render._print_area(sheet)
    for name in names:
        area = sheet["names"].get(name)
        if area and 0 <= area[0] <= last_col and area[1] >= 0:
            return name
    return None


def line_cell(sheet, prefix, code, column):
    """The visible cell of the line `code` in the column (3, 4…): «П10103», the bracketed «_П10123»…"""
    return visible(sheet, f"{prefix}{code}{column}", f"_{prefix}{code}{column}")


def decimals_of(sheet):
    """1 for «тис. грн з одним десятковим знаком» (НП(С)БО 25), else 0 (whole thousands)."""
    for row in sheet["rows"].values():
        for text, _fmt in row["cells"].values():
            if "десятковим знаком" in text and "одним" in text:
                return 1
    return 0


# ---------------------------------------------------------------- the amounts


def dec(value):
    return Decimal(str(value or 0))


def thousands(value, decimals):
    """Hryvnias -> thousands with the decimals of the form, half up."""
    return (dec(value) / 1000).quantize(Decimal(1) if not decimals else Decimal("0.1"), ROUND_HALF_UP)


def amount(value, decimals, brackets=False):
    """The text of an amount on the form: «1 234» / «1 234,5»; a negative one or a line «у дужках» in brackets; zero is
    empty."""
    value = dec(value)
    if not value:
        return ""
    text = f"{abs(value):,.{decimals}f}".replace(",", " ").replace(".", ",")
    return f"({text})" if value < 0 or brackets else text


# ---------------------------------------------------------------- the header


def _legal_form(full_name):
    upper = (full_name or "").upper()
    for prefix, title, code in LEGAL_FORMS:
        if upper.startswith(prefix):
            return title, code
    return "", ""


def _activity(code):
    if not code:
        return "", ""
    row = frappe.db.get_value("Economic Activity", code, ["*"], as_dict=True) if frappe.db.exists(
        "Economic Activity", code) else None
    if not row:
        return "", code
    number = row.get("code") or row.get("kved_code") or code
    title = row.get("title") or row.get("activity_name") or row.get("name1") or ""
    return title, number


def report_period(doc):
    """(start, end) of the year of the statements up to the end of the period of the report."""
    end = getdate(doc.period_to)
    return getdate(f"{end.year}-01-01"), end


def period_text(doc):
    """«за 2025 рік», «за I квартал 2025 р.», «за I півріччя 2025 р.», «за 9 місяців 2025 р.»."""
    end = getdate(doc.period_to)
    months = end.month
    if months == 12:
        return f"за {end.year} рік"
    return {3: f"за I квартал {end.year} р.", 6: f"за I півріччя {end.year} р.", 9: f"за 9 місяців {end.year} р."}.get(
        months, f"за {months} місяців {end.year} р.")


def balance_date_text(doc):
    """«на 31 грудня 2025 р.»"""
    end = getdate(doc.period_to)
    return f"на {end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year} р."


def header(doc, head, sheet, average=None):
    """The header cells of a financial statement sheet (the names of 1С: ОргНазв, ОргКодЕДРПОУ, Дата… of the codes)."""
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "legal_address", "phone",
                                                                  "main_kved"], as_dict=True) or {}
    name = org.full_name or org.title or doc.organization
    form_title, form_code = _legal_form(name)
    kved_title, kved_code = _activity(org.main_kved)
    end = getdate(doc.period_to)
    # «Дата (рік, місяць, число)» of the codes: the first day after the period of the statements
    code_date = end + timedelta(days=1)
    address = ", ".join(x for x in (org.legal_address, org.phone) if x)
    values = {
        "ОргНазв": name, "ОргКодЕДРПОУ": org.edrpou or "", "ОргОПФГ": form_title, "ОргКодОПФГ": form_code,
        "ОргВЭД": kved_title, "ОргКодКВЕД": kved_code, "ОргПочтАдрес": address,
        "ДатаКонцаПериодаОтчетаГод": str(code_date.year), "ДатаКонцаПериодаОтчетаМесяц": f"{code_date.month:02d}",
        "ДатаКонцаПериодаОтчетаЧисло": f"{code_date.day:02d}", "ДатаБаланса": balance_date_text(doc),
        "ПериодОтчета": period_text(doc), "ОргДиректор": head.get("HBOS") or "", "ОргБухгалтер": head.get("HBUH") or "",
        "ЗаполненоПоПСБУ": "V",
    }
    if average is not None:
        values["ССЧ"] = values["СреднеспКво"] = str(int(average)) if average else ""
    return {k: v for k, v in values.items() if k in sheet["names"]}


def average_headcount(doc):
    from beeone_app.tax_reporting.forms.common import average_headcount as count

    start, end = report_period(doc)
    return count(doc.organization, start, end)


def manual_rows(doc, section=None):
    """{code: (value, opening)} of the lines of the report changed by hand (they win over the ledger)."""
    out = {}
    for row in doc.get("rows") or []:
        if not row.get("is_manual") or (section and row.get("section") != section):
            continue
        opening = None
        if (row.get("formula") or "").startswith("opening="):
            opening = flt(row.formula.split("=", 1)[1])
        out[row.row_code] = (flt(row.value), opening)
    return out
