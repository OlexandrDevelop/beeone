"""FIN-325 drill-down, header and export helpers for Income Expense Cash Report.

Double clicking on an item opens the Income Expense Item form;
double clicking on an amount column lists payment documents of that item and period
(date, document, counterparty, item, amount).
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import flt, formatdate, get_first_day, get_last_day, getdate

from beeone_app.finance.report.income_expense_cash_report.calc import (
    MONTHS_UK,
    _document_counterparty,
    record_counterparty,
)
from beeone_app.finance.report.income_expense_cash_report.income_expense_cash_report import (
    ROLES,
    cash_organizations,
    expand_item_group,
)

DOCTYPE_ITEM = "Income Expense Item"
DOCTYPE_REGISTER = "Income Expense Cash Basis"
NOTE_CASH_METHOD = "Касовий метод"
ALL_ORGANIZATIONS = "Усі"


class DocumentList(list):
    """List of payment documents that also supports dict-like access and column metadata."""

    def __init__(self, items, columns=None, **kwargs):
        super().__init__(items)
        self.columns = columns or []
        self._meta = dict(kwargs)
        self._meta["columns"] = self.columns
        self._meta["rows"] = items
        self._meta["documents"] = items
        self._meta["entries"] = items
        for k, v in self._meta.items():
            setattr(self, k, v)

    def __getitem__(self, key):
        if isinstance(key, str):
            if key in ("rows", "documents", "entries", "data"):
                return list(self)
            return self._meta.get(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key in ("rows", "documents", "entries", "data"):
            return list(self)
        return self._meta.get(key, default)


class HeaderText(str):
    """Header string that also provides dictionary access to individual components."""

    def __new__(cls, text, **data):
        obj = super().__new__(cls, text)
        obj._data = dict(data)
        for k, v in data.items():
            setattr(obj, k, v)
        return obj

    def __getitem__(self, key):
        if isinstance(key, str):
            return self._data.get(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self._data.get(key, default)


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def _parse_json(val):
    if isinstance(val, str):
        try:
            return json.loads(val)
        except (ValueError, TypeError):
            return val
    return val


def _resolve_item(row_key):
    """Find the Income Expense Item name by row_key dict, code, or title."""
    data = _parse_json(row_key)
    if isinstance(data, dict):
        item = (
            data.get("item")
            or data.get("name")
            or data.get("income_expense_item")
            or data.get("row_label")
        )
    else:
        item = str(data or "").strip()

    if not item:
        return None
    if frappe.db.exists(DOCTYPE_ITEM, item):
        return item
    found = frappe.db.get_value(DOCTYPE_ITEM, {"title": item}, "name")
    if found:
        return found
    found = frappe.db.get_value(DOCTYPE_ITEM, {"code": item}, "name")
    if found:
        return found
    return item


def _is_amount_column(col):
    if not col:
        return False
    col_str = str(col).strip()
    if col_str.startswith("period_") or col_str.startswith("ytd_"):
        return True
    if col_str in ("total", "income", "expense", "result", "ytd", "amount", "сума"):
        return True
    low = col_str.lower()
    if any(m in low for m in MONTHS_UK) or re.search(r"\b\d{4}-\d{2}\b", col_str) or re.search(r"\bQ[1-4]\b", col_str, re.IGNORECASE):
        return True
    return False


def _period_dates(column, filters):
    """Determine (start_date, end_date) corresponding to the clicked column."""
    filters = frappe._dict(filters or {})
    default_from = filters.get("period_from")
    default_to = filters.get("period_to")
    if not column or column in ("total", "income", "expense", "result", "amount", "сума"):
        return getdate(default_from), getdate(default_to)

    col = str(column)
    if col.startswith("ytd_") or col == "ytd":
        end = getdate(default_to)
        m = re.search(r"(\d{4})-(\d{2})", col)
        if m:
            year, month = int(m.group(1)), int(m.group(2))
            end = get_last_day(getdate(f"{year}-{month:02d}-01"))
            if default_to:
                end = min(end, getdate(default_to))
        start = end.replace(month=1, day=1)
        return start, end

    m = re.search(r"(\d{4})-(\d{2})", col)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        start = getdate(f"{year}-{month:02d}-01")
        end = get_last_day(start)
        if default_to:
            end = min(end, getdate(default_to))
        return start, end

    mq = re.search(r"(\d{4})?-?Q([1-4])", col, re.IGNORECASE)
    if mq:
        year = int(mq.group(1)) if mq.group(1) else (getdate(default_from).year if default_from else 2026)
        q = int(mq.group(2))
        start_month = 3 * (q - 1) + 1
        start = getdate(f"{year}-{start_month:02d}-01")
        end = get_last_day(getdate(f"{year}-{start_month + 2:02d}-01"))
        if default_to:
            end = min(end, getdate(default_to))
        return start, end

    col_lower = col.lower()
    for idx, month_name in enumerate(MONTHS_UK, start=1):
        if month_name in col_lower:
            year_match = re.search(r"\b(\d{4})\b", col)
            year = int(year_match.group(1)) if year_match else (getdate(default_from).year if default_from else 2026)
            start = getdate(f"{year}-{idx:02d}-01")
            end = get_last_day(start)
            if default_to:
                end = min(end, getdate(default_to))
            return start, end

    return getdate(default_from), getdate(default_to)


@frappe.whitelist()
def drilldown(row_key, column=None, filters=None):
    """Double-click drilldown handler for Income Expense Cash Report.

    Click on item -> opens Income Expense Item form.
    Click on amount -> list of payment documents (date, document, counterparty, item, amount).
    """
    _check_access()
    if isinstance(filters, str):
        filters = _parse_json(filters)
    filters = frappe._dict(filters or {})

    parsed_row = _parse_json(row_key)
    if not column and isinstance(parsed_row, dict):
        column = parsed_row.get("column") or parsed_row.get("fieldname")

    # Item card click
    if not _is_amount_column(column):
        item = _resolve_item(row_key)
        if not item or not frappe.db.exists(DOCTYPE_ITEM, item):
            frappe.throw(_("Статтю доходів і витрат не знайдено"))
        frappe.has_permission(DOCTYPE_ITEM, "read", doc=item, throw=True)
        return {
            "kind": "document",
            "doctype": DOCTYPE_ITEM,
            "name": item,
        }

    # Amount column click: list payment documents
    start_date, end_date = _period_dates(column, filters)
    item = _resolve_item(row_key)

    conditions = ["posting_date between %(start_date)s and %(end_date)s"]
    values = {"start_date": start_date, "end_date": end_date}

    if item:
        items = expand_item_group(item)
        if items:
            conditions.append("income_expense_item in %(items)s")
            values["items"] = tuple(items)

    org = filters.get("organization")
    if org:
        frappe.has_permission("Organization", "read", doc=org, throw=True)
        conditions.append("organization = %(org)s")
        values["org"] = org
    elif filters.get("organizations"):
        conditions.append("organization in %(organizations)s")
        values["organizations"] = tuple(filters.organizations)

    b_line = filters.get("business_line") or (parsed_row.get("business_line") if isinstance(parsed_row, dict) else None)
    if b_line:
        conditions.append("business_line = %(business_line)s")
        values["business_line"] = b_line

    cp = filters.get("counterparty") or (parsed_row.get("counterparty") if isinstance(parsed_row, dict) else None)

    sql = f"""
        select posting_date, organization, business_line, income_expense_item,
               income, expense, payment_document_type, payment_document,
               settlement_document_type, settlement_document
        from `tabIncome Expense Cash Basis`
        where {" and ".join(conditions)}
        order by posting_date asc, line_no asc
    """
    records = frappe.db.sql(sql, values, as_dict=True)

    row_type = parsed_row.get("type") if isinstance(parsed_row, dict) else None
    if not row_type and item:
        item_kind = frappe.db.get_value(DOCTYPE_ITEM, item, "item_kind")
        if item_kind in ("income", "expense"):
            row_type = item_kind

    cache = {}
    item_titles = {}
    rows = []

    for r in records:
        r_cp = record_counterparty(r, cache)
        if cp and r_cp != cp:
            continue

        inc = flt(r.income)
        exp = flt(r.expense)

        if row_type == "income":
            amount = inc
        elif row_type == "expense":
            amount = exp
        else:
            amount = inc if inc else -exp

        if not amount:
            continue

        item_name = r.income_expense_item
        if item_name not in item_titles:
            item_titles[item_name] = frappe.db.get_value(DOCTYPE_ITEM, item_name, "title") or item_name
        item_title = item_titles[item_name]

        doc_name = r.payment_document or ""
        doc_type = r.payment_document_type or ""
        doc_label = f"{doc_type} {doc_name}".strip() if doc_type else (doc_name or _("Без документа"))

        row = frappe._dict(
            date=str(r.posting_date),
            posting_date=str(r.posting_date),
            document=doc_label,
            payment_document=doc_name,
            payment_document_type=doc_type,
            counterparty=r_cp or "",
            item=item_title,
            income_expense_item=item_name,
            amount=round(amount, 2),
            сума=round(amount, 2),
            стаття=item_title,
            контрагент=r_cp or "",
            документ=doc_label,
            дата=str(r.posting_date),
        )
        rows.append(row)

    columns = [
        {"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 110},
        {"fieldname": "document", "label": _("Payment Document"), "fieldtype": "Data", "width": 200},
        {"fieldname": "counterparty", "label": _("Counterparty"), "fieldtype": "Link", "options": "Counterparty", "width": 180},
        {"fieldname": "item", "label": _("Item"), "fieldtype": "Link", "options": DOCTYPE_ITEM, "width": 200},
        {"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "precision": 2, "width": 130},
    ]

    return DocumentList(rows, columns=columns)


@frappe.whitelist()
def get_header(filters=None):
    """Header line and components: period, organization (or «Усі»), and note «Касовий метод»."""
    if isinstance(filters, str):
        filters = _parse_json(filters)
    filters = frappe._dict(filters or {})

    org = filters.get("organization")
    if org:
        org_title = frappe.db.get_value("Organization", org, "title") or org
        org_text = org_title
    else:
        org_text = ALL_ORGANIZATIONS

    p_from = filters.get("period_from")
    p_to = filters.get("period_to")
    if p_from and p_to:
        period_text = f"{formatdate(p_from, 'dd.mm.yyyy')} – {formatdate(p_to, 'dd.mm.yyyy')}"
    elif p_to:
        period_text = f"до {formatdate(p_to, 'dd.mm.yyyy')}"
    else:
        period_text = ""

    note = NOTE_CASH_METHOD

    parts = []
    if period_text:
        parts.append(f"Період: {period_text}")
    parts.append(f"Організація: {org_text}")
    parts.append(note)
    full_text = " · ".join(parts)

    return HeaderText(
        full_text,
        period=period_text,
        organization=org_text,
        note=note,
        title=_("Доходи і витрати (касовий метод)"),
        lines=parts,
    )


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Export Income Expense Cash Report to Excel or PDF."""
    from frappe.beeone import report_export as export
    from beeone_app.finance.report.income_expense_cash_report.income_expense_cash_report import report_rows

    if isinstance(filters, str):
        filters = _parse_json(filters)
    filters = frappe._dict(filters or {})

    columns, rows = report_rows(filters)
    header = get_header(filters)

    table = {
        "title": _("Доходи і витрати (касовий метод)"),
        "lines": getattr(header, "lines", [str(header)]),
        "columns": columns,
        "rows": rows,
    }

    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"income_expense_cash_report.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"
