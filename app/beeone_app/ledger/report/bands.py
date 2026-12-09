# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The two-tier header of the accounting reports, as in 1C: a band over the columns of one balance or turnover
(«Сальдо на початок періоду» over «Дебет» | «Кредит»), a column without a band takes both rows of the header.

A column carries its band in `bo_band` (the platform query_report.js draws the upper tier from it, the columns with
the same band in a row share one cell) and a short lower label. The band is the translated text: the screen shows it
as it is given. The Excel/PDF files of a report with its own export (`frappe.beeone.report_export`) get the same
header with merged cells through `to_xlsx` / `to_pdf` here: a column of the table model carries its band in `band`.
"""

from io import BytesIO

from frappe import _

STAGES = ("opening", "turnover", "closing")
STAGE_BANDS = {
    "opening": "Сальдо на початок періоду",
    "turnover": "Обороти за період",
    "closing": "Сальдо на кінець періоду",
}
# (stage, band) as the resources of the tab «Структура» name the balances and the turnover
STAGE_RESOURCES = tuple(STAGE_BANDS.items())
SIDE_LABELS = {"dr": "Debit", "cr": "Credit"}
# the lower label of a side of a measure: «Кількість Дт», «Валютна сума Дт»
MEASURE_SIDE_LABELS = {
    "qty": {"dr": "Quantity Dr", "cr": "Quantity Cr"},
    "cur": {"dr": "Currency Amount Dr", "cr": "Currency Amount Cr"},
}
CURRENT_BALANCE = "Поточне сальдо"
OFF_BALANCE = "Позабалансові обороти"


def stage_band(stage):
    """«Сальдо на початок періоду» / «Обороти за період» / «Сальдо на кінець періоду»; None for another key."""
    return _(STAGE_BANDS[stage]) if stage in STAGE_BANDS else None


def side_label(side, measure="amount"):
    """The lower label of a Dr / Cr column: «Дебет» / «Кредит» of the amount, «Кількість Дт» of the quantity."""
    if measure in MEASURE_SIDE_LABELS:
        return _(MEASURE_SIDE_LABELS[measure][side])
    return _(SIDE_LABELS[side])


def side_columns(fieldname, measure="amount", fieldtype="Currency", precision=2, width=140, stages=STAGES):
    """The Dr / Cr columns of the balances and the turnover under their bands: `fieldname(stage, side)` gives the
    field of a column (the fieldnames of a report stay as they are)."""
    return [
        {
            "fieldname": fieldname(stage, side),
            "label": side_label(side, measure),
            "bo_band": stage_band(stage),
            "fieldtype": fieldtype,
            "precision": precision,
            "width": width,
        }
        for stage in stages
        for side in ("dr", "cr")
    ]


# ---------------------------------------------------------------- files (the table model of report_export)


def table_columns(columns, kind):
    """Columns of the table model from the report columns: key, label, band and `kind(column)`."""
    return [
        {"key": c["fieldname"], "label": c["label"], "band": c.get("bo_band"), "kind": kind(c)} for c in columns
    ]


def header_rows(columns):
    """The two rows of the header of a table model (`report_export` draws them in a PDF): a column without a band
    takes both rows, a band spans its columns in the first row and their labels stand in the second. None when no
    column has a band."""
    if not any(col.get("band") for col in columns):
        return None
    top, bottom = [], []
    run = None
    for col in columns:
        band = col.get("band")
        if band and run is not None and run["label"] == band:
            run["colspan"] += 1
        elif band:
            run = {"label": band, "colspan": 1, "rowspan": 1}
            top.append(run)
        else:
            run = None
            top.append({"label": col.get("label") or "", "colspan": 1, "rowspan": 2})
        if band:
            bottom.append({"label": col.get("label") or "", "colspan": 1, "rowspan": 1})
    return [top, bottom]


def with_header(table):
    """The table model with its two-tier header (`header`) when its columns have bands."""
    rows = header_rows(table["columns"])
    return {**table, "header": rows} if rows else table


def _spans(columns):
    """[(first index, last index, band or None)] of the columns, 1-based: a run of one band, or one column."""
    out = []
    for i, col in enumerate(columns, start=1):
        band = col.get("band")
        if band and out and out[-1][2] == band and out[-1][1] == i - 1:
            out[-1] = (out[-1][0], i, band)
        else:
            out.append((i, i, band))
    return out


def to_xlsx(table):
    """Excel file of a table model with the two-tier header in merged cells. `report_export.to_xlsx` writes the
    header in one row (title, the lines, an empty row, the header); a row is put above it for the bands."""
    from copy import copy

    from frappe.beeone import report_export as export
    from openpyxl import load_workbook

    content = export.to_xlsx(table)
    columns = table["columns"]
    if not any(col.get("band") for col in columns):
        return content
    wb = load_workbook(BytesIO(content))
    ws = wb.active
    r = 3 + len(table.get("lines") or [])
    if ws.cell(r, 1).value != export.table_labels(table)[0]:
        return content  # not the layout this expects: the file keeps its one-row header
    ws.insert_rows(r)
    ws.row_dimensions[r].height = ws.row_dimensions[r + 1].height
    for first, last, band in _spans(columns):
        for i in range(first, last + 1):
            head, top = ws.cell(r + 1, i), ws.cell(r, i)
            top.font, top.fill, top.border, top.alignment = (
                copy(head.font), copy(head.fill), copy(head.border), copy(head.alignment)
            )
        if band:
            ws.cell(r, first, band)
            if last > first:
                ws.merge_cells(start_row=r, start_column=first, end_row=r, end_column=last)
        else:
            ws.cell(r, first, ws.cell(r + 1, first).value)
            ws.cell(r + 1, first).value = None
            ws.merge_cells(start_row=r, start_column=first, end_row=r + 1, end_column=first)
    ws.freeze_panes = ws.cell(r + 2, 1)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(table):
    """PDF file of a table model with the two-tier header (colspan / rowspan of `report_export`)."""
    from frappe.beeone import report_export as export

    return export.to_pdf(with_header(table))


def to_file(table, file_type):
    return to_pdf(table) if file_type == "pdf" else to_xlsx(table)
