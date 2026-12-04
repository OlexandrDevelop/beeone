# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-049: Sales Invoice for Payment list data (docs/продажі/рахунок-на-оплату.md, «Форми › Форма списку», «Права»).

The rows come from one `get_list` call (it applies the roles and the User Permissions: organizations, counterparty
access groups); «Оплачено», «Залишок» and the status come from `list_statuses` (PRD-046): two queries for all the rows.
The status filter is calculated on the server from the register, never stored.
"""

import frappe
from frappe import _
from frappe.utils import cint

from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_status import (
    INVALID,
    NOT_PAID,
    OVERDUE,
    PAID,
    PARTIAL,
    UNPOSTED,
    list_statuses,
)
from beeone_app.sales.platform import STATUS_COLORS

DOCTYPE = "Sales Invoice for Payment"
COLUMNS = (
    ("name", "Номер"),
    ("posting_date", "Дата"),
    ("counterparty", "Контрагент"),
    ("document_amount", "Сума"),
    ("currency", "Валюта"),
    ("paid", "Оплачено"),
    ("balance", "Залишок"),
    ("due_date", "Оплатити до"),
    ("status", "Статус"),
    ("responsible", "Відповідальний"),
)
STATUSES = (UNPOSTED, NOT_PAID, PARTIAL, PAID, OVERDUE, INVALID)
ORDER_BY = "posting_date desc, posting_time desc, creation desc"
FIELDS = [
    "name", "posting_date", "posting_time", "counterparty", "document_amount", "currency", "due_date",
    "responsible", "owner", "docstatus", "deletion_mark",
]
DEFAULT_COLOR = "gray"


def columns():
    return [{"fieldname": fieldname, "label": _(label)} for fieldname, label in COLUMNS]


def current_employee(user=None):
    return frappe.db.get_value("Employee", {"user": user or frappe.session.user}, "name")


def build_filters(counterparty=None, responsible=None, extra=None):
    filters = dict(extra) if isinstance(extra, dict) else {}
    for fieldname, value in (("counterparty", counterparty), ("responsible", responsible)):
        if value:
            filters[fieldname] = value
    filters.setdefault("deletion_mark", 0)
    return filters


def _only_mine(user=None):
    """OR filters: the author is the current user or the responsible is their employee."""
    user = user or frappe.session.user
    or_filters = [["owner", "=", user]]
    employee = current_employee(user)
    if employee:
        or_filters.append(["responsible", "=", employee])
    return or_filters


def _rows(filters, only_mine=0, order_by=ORDER_BY):
    return frappe.get_list(
        DOCTYPE,
        filters=filters,
        or_filters=_only_mine() if cint(only_mine) else None,
        fields=FIELDS,
        order_by=order_by,
        limit_page_length=0,
    )


def _color(status) -> str:
    return STATUS_COLORS[DOCTYPE].get(status, DEFAULT_COLOR)


@frappe.whitelist()
def get_list_data(filters=None, order_by=None, start=0, limit=None, counterparty=None, responsible=None,
                  status=None, only_mine=0):
    """Rows of the list, newest first, with the paid amount, the balance and the coloured status.

    With a `status` the whole selection is checked against the register (two queries) and then paged; without it
    only the requested page is calculated.
    """
    extra = frappe.parse_json(filters) if isinstance(filters, str) else filters
    where = build_filters(counterparty, responsible, extra)
    data = _rows(where, only_mine, order_by or ORDER_BY)
    start, limit = cint(start), cint(limit)
    statuses = {}
    if status:
        if status not in STATUSES:
            frappe.throw(_("Невідомий статус рахунку: {0}").format(status))
        statuses = list_statuses([row.name for row in data])
        data = [row for row in data if status in statuses.get(row.name, {}).get("labels", ())]
    data = data[start:start + limit] if limit else data[start:]
    if not statuses or limit or start:
        statuses = list_statuses([row.name for row in data])
    for row in data:
        info = statuses.get(row.name, {})
        row["paid"] = info.get("paid", 0)
        row["balance"] = info.get("balance", row.document_amount)
        row["status"] = info.get("status", UNPOSTED)
        row["status_labels"] = info.get("labels", [row["status"]])
        row["status_color"] = _color(row["status"])
    return {"columns": columns(), "data": data, "indicator": "status_color"}


@frappe.whitelist()
def get_statuses(names):
    """`{name: {status, color, paid, balance}}` for the invoices of a page; the rows the user may not read are left out."""
    names = frappe.parse_json(names) if isinstance(names, str) else names
    allowed = frappe.get_list(DOCTYPE, filters={"name": ["in", names or []]}, pluck="name", limit_page_length=0)
    return {
        name: {"status": info["status"], "color": _color(info["status"]), "paid": info["paid"],
               "balance": info["balance"]}
        for name, info in list_statuses(allowed).items()
    }


@frappe.whitelist()
def get_filter_names(status=None, only_mine=0):
    """Names of the invoices that match the quick filters that cannot be a plain field filter."""
    data = _rows({"deletion_mark": 0}, only_mine)
    if status:
        statuses = list_statuses([row.name for row in data])
        data = [row for row in data if status in statuses.get(row.name, {}).get("labels", ())]
    return [row.name for row in data]


@frappe.whitelist()
def get_list_settings():
    """Metadata for the client: quick filters, sorting, status colours."""
    return {
        "quick_filters": ["counterparty", "status", "responsible", "only_mine"],
        "columns": columns(),
        "sort": ORDER_BY,
        "statuses": [{"name": s, "label": _(s), "color": _color(s)} for s in STATUSES],
    }
