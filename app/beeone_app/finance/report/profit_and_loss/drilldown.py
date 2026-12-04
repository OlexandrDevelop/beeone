"""Profit And Loss drill-down, header and export (FIN-367).

Amount -> registrar documents of the Income Expense register (date, document, item, business line, amount);
item -> the Income Expense Item card; «Собівартість реалізації» -> the report «Валовий прибуток» with the same filters.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate

from beeone_app.finance.enums import result_group_of
from beeone_app.finance.report.profit_and_loss.closed_months import IS_CLOSING_ALLOCATION

DOCTYPE_ITEM = "Income Expense Item"
GROSS_PROFIT_REPORT = "Gross Profit Report"
COST_GROUP = "cost_of_goods"
ALLOCATED_GROUP = "allocated_expense"
ALL_ORGANIZATIONS = "Усі"
AMOUNT_COLUMNS = ("amount", "total", "gross_profit", "net_result")
ROLES = ("Бухгалтер-обліковець", "Керівник", "Адміністратор")
AMOUNT_PRECISION = 2


def _loads(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Недостатньо прав"), frappe.PermissionError)


def _is_amount_column(column):
    column = str(column or "")
    return column in AMOUNT_COLUMNS or column.startswith("period_")


def _column_range(column, filters):
    """Dates of the clicked column: a period column covers its period, the others the whole range."""
    from beeone_app.finance.report.profit_and_loss.calc import period_parts

    column = str(column or "")
    if column.startswith("period_"):
        key = column[len("period_"):]
        for part_key, _label, period_from, period_to in period_parts(filters):
            if part_key == key:
                return getdate(period_from), getdate(period_to)
    return getdate(filters.period_from), getdate(filters.period_to)


def _row_item(row):
    item = row.get("income_expense_item")
    if item and frappe.db.exists(DOCTYPE_ITEM, item):
        return item
    return None


def gross_profit_route(filters, start, end, business_line=None):
    """Route and filters to open «Валовий прибуток» with the period, organization and business line of the report."""
    report_filters = {"date_from": str(start), "date_to": str(end)}
    business_line = business_line or filters.get("business_line")
    if filters.get("organization"):
        report_filters["organization"] = filters.organization
    if business_line:
        report_filters["business_line"] = business_line
    if filters.get("department"):
        report_filters["department"] = filters.department
    return {"kind": "report", "report": GROSS_PROFIT_REPORT, "filters": report_filters}


def register_documents(filters, start, end, business_line=None, item=None, result_group=None):
    """Registrar documents of the register movements behind an amount, sorted by date."""
    from beeone_app.finance.report.profit_and_loss.profit_and_loss import expand_item_group

    allocated = result_group == ALLOCATED_GROUP
    conditions = ["ie.posting_date between %(start)s and %(end)s"]
    conditions.append(IS_CLOSING_ALLOCATION if allocated else f"not {IS_CLOSING_ALLOCATION}")
    values = {"start": start, "end": end}
    for field in ("organization", "department"):
        if filters.get(field):
            conditions.append(f"ie.{field} = %({field})s")
            values[field] = filters.get(field)
    business_line = business_line or filters.get("business_line")
    if business_line:
        conditions.append("ie.business_line = %(business_line)s")
        values["business_line"] = business_line
    wanted = item or filters.get("income_expense_item")
    if wanted:
        items = expand_item_group(wanted)
        if not items:
            return []
        conditions.append("ie.income_expense_item in %(items)s")
        values["items"] = tuple(items)

    records = frappe.db.sql(
        f"""
        select ie.posting_date, ie.registrar_type, ie.registrar, ie.business_line, bl.title as business_line_title,
            ie.income_expense_item as item, item.title as item_title, item.item_kind, item.expense_class,
            item.predefined_id, ie.income, ie.expense
        from `tabIncome Expense` ie
        join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        left join `tabBusiness Line` bl on bl.name = ie.business_line
        where {" and ".join(conditions)}
        order by ie.posting_date, ie.registrar_type, ie.registrar, ie.line_no
        """,
        values,
        as_dict=True,
    )
    rows = []
    for record in records:
        if result_group and result_group_of(record.item_kind, record.expense_class, record.predefined_id) != result_group:
            continue
        amount = flt(record.income if record.item_kind == "income" else record.expense, AMOUNT_PRECISION)
        rows.append(
            {
                "date": str(record.posting_date),
                "document": f"{record.registrar_type} {record.registrar}".strip(),
                "registrar_type": record.registrar_type,
                "registrar": record.registrar,
                "item": record.item_title,
                "income_expense_item": record.item,
                "business_line": record.business_line_title or record.business_line,
                "amount": amount,
            }
        )
    return rows


def documents_columns():
    return [
        {"fieldname": "date", "label": _("Дата"), "fieldtype": "Date", "width": 110},
        {"fieldname": "document", "label": _("Документ"), "fieldtype": "Data", "width": 240},
        {"fieldname": "item", "label": _("Стаття"), "fieldtype": "Link", "options": DOCTYPE_ITEM, "width": 200},
        {"fieldname": "business_line", "label": _("Напрям діяльності"), "fieldtype": "Data", "width": 180},
        {"fieldname": "amount", "label": _("Сума"), "fieldtype": "Currency", "precision": 2, "width": 130},
    ]


@frappe.whitelist()
def drilldown(row_key, column=None, filters=None):
    """Double click: item -> card; «Собівартість реалізації» -> «Валовий прибуток»; amount -> registrar documents."""
    _check_access()
    filters = frappe._dict(_loads(filters) or {})
    row = _loads(row_key)
    if not isinstance(row, dict):
        row = {"row_label": str(row or "")}
    if filters.get("organization"):
        frappe.has_permission("Organization", "read", doc=filters.organization, throw=True)
    document = row.get("bo_document")
    if isinstance(document, dict) and document.get("doctype") and document.get("name"):
        # a row «Документ-реєстратор»: the document itself
        frappe.has_permission(document["doctype"], "read", doc=document["name"], throw=True)
        return {"kind": "document", "doctype": document["doctype"], "name": document["name"]}
    start, end = _column_range(column, filters)

    group = row.get("result_group")
    item = _row_item(row)
    if not _is_amount_column(column):
        if not item:
            return None
        frappe.has_permission(DOCTYPE_ITEM, "read", doc=item, throw=True)
        return {"kind": "document", "doctype": DOCTYPE_ITEM, "name": item}

    if group == COST_GROUP and row.get("is_group_row"):
        return gross_profit_route(filters, start, end, row.get("business_line"))
    if row.get("is_total") or row.get("is_line_row") or not group:
        return None
    rows = register_documents(
        filters, start, end,
        business_line=row.get("business_line"),
        item=item,
        result_group=None if item else group,
    )
    return {"kind": "documents", "columns": documents_columns(), "rows": rows, "title": row.get("row_label")}


def period_text(filters):
    if filters.get("period_from") and filters.get("period_to"):
        return f"{formatdate(filters.period_from, 'dd.mm.yyyy')} – {formatdate(filters.period_to, 'dd.mm.yyyy')}"
    return ""


def header_parts(filters):
    """Header: period, organization (or «Усі»), the filters in use and the source."""
    organization = ALL_ORGANIZATIONS
    if filters.get("organization"):
        organization = frappe.db.get_value("Organization", filters.organization, "title") or filters.organization
    selections = []
    for field, doctype, caption in (
        ("business_line", "Business Line", _("Напрям діяльності")),
        ("department", "Business Unit", _("Підрозділ")),
        ("income_expense_item", DOCTYPE_ITEM, _("Стаття")),
    ):
        if filters.get(field):
            title = frappe.db.get_value(doctype, filters.get(field), "title") or filters.get(field)
            selections.append(f"{caption}: {title}")
    return {
        "period": period_text(filters),
        "organization": organization,
        "filters": selections,
        "source": filters.get("source") or "Доходи і витрати",
    }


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


@frappe.whitelist()
def get_header(filters=None):
    filters = frappe._dict(_loads(filters) or {})
    parts = header_parts(filters)
    lines = [
        f"{_('Період')}: {parts['period']}",
        f"{_('Організація')}: {parts['organization']}",
        *parts["filters"],
        f"{_('Джерело')}: {parts['source']}",
    ]
    return HeaderText(" · ".join(lines), lines=lines, title=_("Прибутки і збитки"), **parts)


NEGATIVE_FIELDS = ("amount", "gross_profit", "net_result", "total")


def table_model(filters):
    from beeone_app.finance.report.profit_and_loss.profit_and_loss import report_rows

    columns, data, _message = report_rows(frappe._dict(filters))
    header = get_header(filters)
    rows = []
    for row in data:
        negative = [
            name for name, value in row.items()
            if (name in NEGATIVE_FIELDS or name.startswith("period_")) and isinstance(value, (int, float)) and value < 0
        ]
        rows.append(
            {
                "kind": "total" if row.get("is_total") else ("group" if not row.get("indent") else "item"),
                "level": row.get("indent") or 0,
                "bold": bool(row.get("bold") or row.get("is_total")),
                "cells": dict(row),
                "format": {name: {"color": "#FF0000"} for name in negative},
            }
        )
    return {
        "title": header["title"],
        "lines": header["lines"],
        "columns": [
            {
                "key": c["fieldname"],
                "label": c["label"],
                "kind": "label" if c["fieldname"] == "row_label" else ("money" if c.get("fieldtype") == "Currency" else "text"),
            }
            for c in columns
        ],
        "rows": rows,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report as the screen shows it."""
    from frappe.beeone import report_export as export

    _check_access()
    table = table_model(_loads(filters) or {})
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"profit_and_loss.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"
