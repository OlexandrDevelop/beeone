"""PRD-181: drill-down, tones, header, export and self-check of the Gross Profit Report.

Source: docs/продажі/звіт-валовий-прибуток.md (Розшифровка, Оформлення, Перевірка правильності). The source of the cost
is the register «Запаси» (DocType `Stock`, docs/склад/регістр-запаси.md).
"""

import json

import frappe
from frappe import _
from frappe.beeone import report_tones
from frappe.utils import flt, formatdate, getdate

from beeone_app.sales.report.gross_profit_report import compose as report_compose

REGISTER = "Sales Register"
STOCK_REGISTER = "Stock"
SALES_REPORT = "Sales Report"
DOCUMENT_DIMENSION = "sales_document"
REVENUE_COLUMN = "revenue"
COST_COLUMN = "cost"
NEGATIVE = "negative"
UNCOSTED_MARK = "⚠"
UNCOSTED_HINT = "Собівартість не розрахована"
PRELIMINARY_LABEL = "Попередні дані (місяць не закрито)"
COST_OF_GOODS_CLASS = "cost_of_goods"
FIGURES = ("revenue", "cost", "gross_profit", "margin_percent", "markup_percent", "profit_per_unit", "profit_share")
METRIC_COLUMNS = ("revenue", "cost", "gross_profit", "margin_percent", "markup_percent", "qty", "profit_per_unit", "profit_share")
# report parameter -> Sales Report parameter of the same meaning
SALES_REPORT_FILTERS = ("organization", "counterparty", "item", "department", "responsible", "business_line", "display_currency")
SELECTIONS = (
    ("counterparty", "Counterparty", _("Контрагент")),
    ("item", "Item", _("Номенклатура")),
    ("department", "Business Unit", _("Підрозділ")),
    ("responsible", "Employee", _("Відповідальний")),
    ("business_line", "Business Line", _("Напрям діяльності")),
)


def _loads(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def _check_access():
    from beeone_app.sales.report.gross_profit_report import gross_profit_report

    gross_profit_report.check_access()


# --- drill-down -----------------------------------------------------------------------------------------------


def sales_report_filters(filters, row_filters=None) -> dict:
    """Parameters of the «Продажі» report for the report parameters and the grouping values of a row."""
    result = {field: filters[field] for field in SALES_REPORT_FILTERS if filters.get(field)}
    start, end = getdate(filters.get("date_from")), getdate(filters.get("date_to"))
    for field, value in (row_filters or {}).items():
        if field == "month":
            row_start, row_end = report_compose.month_range(value)
            start, end = max(start, row_start), min(end, row_end)
        elif field == "category":
            if value:
                result["category"] = value
        elif field in report_compose.REGISTER_DIMENSIONS and field != DOCUMENT_DIMENSION and value:
            result[field] = value
    result["date_from"], result["date_to"] = str(start), str(end)
    return result


def row_documents(filters, row_filters) -> list:
    """Distinct registrar documents `(registrar_type, registrar)` of the register rows behind a report row."""
    frappe.has_permission(REGISTER, "read", throw=True)
    rows = frappe.get_list(
        REGISTER,
        filters=report_compose.register_filters(filters, row_filters),
        fields=["registrar_type", "registrar"],
        group_by="registrar_type, registrar",
        order_by="registrar",
        limit_page_length=0,
    )
    return [(r.get("registrar_type"), r.get("registrar")) for r in rows]


def stock_route(filters, row_filters):
    """The shipment movements of the register «Запаси» written by the documents of the row (the source of the cost)."""
    documents = row_documents(filters, row_filters)
    stock_filters = {"registrar": ["in", sorted({name for _type, name in documents if name}) or ["\0"]]}
    types = sorted({kind for kind, _name in documents if kind})
    if types:
        stock_filters["registrar_type"] = ["in", types]
    return ["List", STOCK_REGISTER, stock_filters]


def document_type(name):
    return frappe.db.get_value(REGISTER, {DOCUMENT_DIMENSION: name}, "sales_document_type")


def drill(row, column=None, filters=None):
    """The route of a double click: `["Report", "Sales Report", filters]`, `["List", doctype, filters]`,
    `["Form", doctype, name]` or, for a group row, `["Filters", row filters, next grouping level]`. A total row
    opens nothing (None).

    `row` is a row of the composed report (`drill` holds the grouping values of a group); `column` is the
    fieldname of the clicked column: «Виручка» opens the «Продажі» report with the filters of the row, «Собівартість»
    the movements of the register «Запаси» of the row documents, a document row the document form.
    """
    row = _loads(row) or {}
    filters = report_compose.normalize(_loads(filters) or {})
    target = row.get("drill")
    if not target:
        return None

    if target.get("doctype") and target.get("name"):
        return ["Form", target["doctype"], target["name"]]

    row_filters = target.get("filters") or {}
    levels = report_compose.check_group_by(filters.get("group_by"))
    depth = len(row_filters)
    if depth and levels[depth - 1] == DOCUMENT_DIMENSION and row_filters.get(DOCUMENT_DIMENSION) and column not in (REVENUE_COLUMN, COST_COLUMN):
        doctype = document_type(row_filters[DOCUMENT_DIMENSION])
        if doctype:
            return ["Form", doctype, row_filters[DOCUMENT_DIMENSION]]
    if column == REVENUE_COLUMN:
        return ["Report", SALES_REPORT, sales_report_filters(filters, row_filters)]
    if column == COST_COLUMN:
        return stock_route(filters, row_filters)
    if depth >= len(levels):
        return ["List", REGISTER, report_compose.register_filters(filters, row_filters)]
    return ["Filters", dict(row_filters), levels[depth]]


@frappe.whitelist()
def drilldown(row, column=None, filters=None):
    _check_access()
    return drill(row, column, filters)


# --- tones ----------------------------------------------------------------------------------------------------


def _values(row):
    return row.get("values") if isinstance(row.get("values"), dict) else row


def uncosted(row) -> bool:
    """`cost` = 0 and `revenue` ≠ 0."""
    values = _values(row)
    return not flt(values.get("cost")) and bool(flt(values.get("revenue")))


def uncosted_marker(row):
    """`{"mark": "⚠", "hint": "Собівартість не розрахована"}` for a row with an uncalculated cost, otherwise None."""
    if not uncosted(row):
        return None
    return {"mark": UNCOSTED_MARK, "hint": _(UNCOSTED_HINT)}


def tones(row, depth=None) -> dict:
    """Tones of a row by field: `negative` (red) for a negative figure; `_level` is the grey step of the group level."""
    values = _values(row)
    result = {field: NEGATIVE for field in FIGURES if report_tones.is_negative(values.get(field))}
    level = row.get("level") if row.get("level") is not None else row.get("indent")
    result["_level"] = report_tones.step(level or 0, depth or 1)
    return result


# --- header ---------------------------------------------------------------------------------------------------


def preliminary_label(filters):
    """«Попередні дані (місяць не закрито)» when a month of the period is not closed for an organization, else None."""
    from beeone_app.finance.choice import open_months

    months = open_months(
        {"organization": filters.get("organization"), "period_from": filters.get("date_from"), "period_to": filters.get("date_to")}
    )
    return _(PRELIMINARY_LABEL) if months else None


def period_text(filters):
    if filters.get("date_from") and filters.get("date_to"):
        return f"{formatdate(filters['date_from'], 'dd.mm.yyyy')} — {formatdate(filters['date_to'], 'dd.mm.yyyy')}"
    return ""


def currency_caption(filters):
    from beeone_app.company.settings import get_setting

    return filters.get("display_currency") or get_setting("accounting_currency") or ""


class HeaderText(str):
    """Header text that also gives its parts by key."""

    def __new__(cls, text, **data):
        obj = super().__new__(cls, text)
        obj._data = dict(data)
        for key, value in data.items():
            setattr(obj, key, value)
        return obj

    def __getitem__(self, key):
        if isinstance(key, str):
            return self._data.get(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self._data.get(key, default)


def header(filters):
    """Header: title, organization, period, the filled selections, the display currency and, when a month of the
    period is not closed, the preliminary-data label."""
    filters = frappe._dict(_loads(filters) or {})
    organization = filters.get("organization")
    organization = (frappe.db.get_value("Organization", organization, "title") or organization) if organization else _("Усі")
    selections = []
    for field, doctype, caption in SELECTIONS:
        if filters.get(field):
            selections.append(f"{caption}: {frappe.db.get_value(doctype, filters[field], 'title') or filters[field]}")
    title = _("Валовий прибуток")
    note = preliminary_label(filters) if filters.get("date_from") and filters.get("date_to") else None
    lines = [
        f"{_('Організація')}: {organization}",
        f"{_('Період')}: {period_text(filters)}",
        *selections,
        f"{_('Валюта')}: {currency_caption(filters)}",
        *([note] if note else []),
    ]
    return HeaderText(
        " · ".join([title, *lines]),
        lines=lines,
        title=title,
        period=period_text(filters),
        organization=organization,
        filters=selections,
        currency=currency_caption(filters),
        preliminary=note,
    )


@frappe.whitelist()
def get_header(filters=None):
    _check_access()
    return header(filters)


# --- export ---------------------------------------------------------------------------------------------------


def table_model(filters):
    """Table model of `frappe.beeone.report_export`: the group column and the eight figures, the rows as the
    screen shows them (negative profit red, «⚠» on a row with an uncalculated cost)."""
    from beeone_app.sales.report.gross_profit_report.gross_profit_report import get_columns

    filters = frappe._dict(_loads(filters) or {})
    composed = report_compose.compose(filters, filters.get("group_by"), filters.get("columns_by"))
    head = header(filters)
    figure_columns = {c["fieldname"]: c for c in get_columns()}
    depth = report_tones.depth(row["level"] for row in composed["rows"])
    nodes = [*composed["rows"], {"label": _("Всього"), "level": 0, "values": composed["total"], "kind": "total"}]
    rows = []
    for node in nodes:
        is_total = node.get("kind") == "total"
        mark = uncosted_marker(node)
        cells = {"group": f"{node['label']} {mark['mark']}" if mark else node["label"]}
        cells.update({name: node["values"].get(name) for name in METRIC_COLUMNS})
        rows.append(
            {
                "kind": "total" if is_total else "group",
                "level": node["level"],
                "bold": is_total,
                "cells": cells,
                "format": {name: {"color": report_tones.NEGATIVE} for name, tone in tones(node, depth).items() if tone == NEGATIVE},
            }
        )
    kinds = {"Currency": "money", "Float": "qty", "Percent": "percent"}
    columns = [{"key": "group", "label": _("Група"), "kind": "label"}]
    for name in METRIC_COLUMNS:
        column = figure_columns[name]
        columns.append({"key": name, "label": _(column["label"]), "kind": kinds.get(column.get("fieldtype"), "text")})
    return {"title": head["title"], "lines": head["lines"], "columns": columns, "rows": rows}


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report as the screen shows it."""
    from frappe.beeone import report_export as export

    _check_access()
    table = table_model(_loads(filters) or {})
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"gross_profit_report.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


# --- self-check -----------------------------------------------------------------------------------------------


def _check(label, left, right, precision=2):
    left, right = flt(left, precision), flt(right, precision)
    return {"label": label, "left": left, "right": right, "diff": flt(left - right, precision), "ok": left == right}


def _skipped(label, reason):
    return {"label": label, "skipped": True, "reason": reason, "ok": True}


def _closed_segments(filters):
    """(organization, from, to) of every month of the period that is closed for the organization."""
    from frappe.utils import get_last_day

    from beeone_app.finance.choice import month_starts, report_organizations
    from beeone_app.finance.report.profit_and_loss.closed_months import is_closed

    start, end = getdate(filters.date_from), getdate(filters.date_to)
    return [
        (organization, max(month, start), min(get_last_day(month), end))
        for organization in report_organizations(filters.get("organization"))
        for month in month_starts(start, end)
        if is_closed(organization, month)
    ]


def _register_cost(filters, organization, start, end) -> float:
    segment = frappe._dict(filters, organization=organization, date_from=str(start), date_to=str(end))
    rows = frappe.get_list(
        REGISTER,
        filters=report_compose.register_filters(segment),
        fields=[{"SUM": "cost", "as": "cost"}],
        limit_page_length=0,
    )
    return flt(rows[0].get("cost")) if rows else 0.0


def _income_expense_cost(filters, organization, start, end) -> float:
    items = frappe.get_all("Income Expense Item", filters={"expense_class": COST_OF_GOODS_CLASS}, pluck="name")
    if not items:
        return 0.0
    condition = {
        "organization": organization,
        "income_expense_item": ["in", items],
        "posting_date": ["between", [str(start), str(end)]],
    }
    for field in ("department", "business_line"):
        if filters.get(field):
            condition[field] = filters[field]
    rows = frappe.get_all("Income Expense", filters=condition, fields=[{"SUM": "expense", "as": "expense"}])
    return flt(rows[0].get("expense")) if rows else 0.0


def selfcheck(filters) -> list:
    """The three invariants of «Перевірка правильності»; each is `{"label", "left", "right", "diff", "ok"}`
    (or `{"skipped": True, "reason"}` when it cannot be checked for these parameters).

    1. Σ `revenue` = Σ `amount` of the «Продажі» report with the same parameters;
    2. Σ `cost` = the turnover of the cost of sales of the register «Доходи і витрати» (closed months only);
    3. `gross_profit = revenue − cost` on every level.
    """
    from beeone_app.sales.report.sales_report import compose as sales_compose

    filters = report_compose.normalize(_loads(filters) or {})
    report = report_compose.compose(filters, filters.get("group_by"))
    checks = []

    label = _("Σ виручки = Σ суми звіту «Продажі»")
    if filters.get("only_costed"):
        checks.append(_skipped(label, _("У звіті «Продажі» немає відбору за розрахованою собівартістю")))
    else:
        sales = sales_compose.compose(sales_report_filters(filters), ["item"])["total"]["amount"]
        checks.append(_check(label, report["total"]["revenue"], sales))

    label = _("Σ собівартості = обороти собівартості реалізації регістра «Доходи і витрати»")
    unmatched = [f for f in ("counterparty", "item", "responsible") if filters.get(f)]
    segments = _closed_segments(filters)
    if unmatched:
        checks.append(_skipped(label, _("Регістр «Доходи і витрати» не містить відбору за контрагентом, номенклатурою, відповідальним")))
    elif filters.get("only_costed"):
        checks.append(_skipped(label, _("Відбір за розрахованою собівартістю")))
    elif not segments:
        checks.append(_skipped(label, _("Немає закритих місяців")))
    else:
        cost = sum(_register_cost(filters, *segment) for segment in segments)
        booked = sum(_income_expense_cost(filters, *segment) for segment in segments)
        checks.append(_check(label, cost, booked))

    nodes = [*report["rows"], {"values": report["total"]}]
    broken = [n for n in nodes if flt(n["values"]["gross_profit"], 2) != flt(n["values"]["revenue"] - n["values"]["cost"], 2)]
    checks.append(
        {
            "label": _("Прибуток = виручка − собівартість на кожному рівні"),
            "left": len(nodes) - len(broken),
            "right": len(nodes),
            "diff": len(broken),
            "ok": not broken,
        }
    )
    return checks


@frappe.whitelist()
def run_selfcheck(filters=None):
    _check_access()
    return {"checks": selfcheck(_loads(filters) or {})}
