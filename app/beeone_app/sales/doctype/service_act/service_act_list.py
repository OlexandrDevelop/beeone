# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-099: Service Act list data and calculated statuses (docs/продажі/акт-виконаних-робіт.md, «Статуси», «Форми»).

The rows come from one `get_list` call (it applies the roles and the User Permissions: organizations, counterparty
access groups). The statuses are calculated, they are not a catalogue of states: «Не проведено» (docstatus 0),
«Проведено» (docstatus 1), «Скасовано» (docstatus 2) and the payment label «Оплачено» / «Не оплачено» from the register
«Customer Settlements». Only under `by_documents` the register keeps the act as `settlement_document`; under
`by_contract` the debt has no document key, so no payment label is calculated. One grouped query serves the page.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

DOCTYPE = "Service Act"
COLUMNS = (
    ("name", "Номер"),
    ("posting_date", "Дата"),
    ("counterparty", "Контрагент"),
    ("document_amount", "Сума"),
    ("customer_order", "Замовлення"),
    ("responsible", "Відповідальний"),
    ("status", "Статус"),
)
ORDER_BY = "posting_date desc, posting_time desc, creation desc"
EPSILON = 0.005

DRAFT, POSTED, PAID, UNPAID, CANCELLED = "Не проведено", "Проведено", "Оплачено", "Не оплачено", "Скасовано"
COLORS = {DRAFT: "gray", POSTED: "blue", PAID: "green", UNPAID: "orange", CANCELLED: "red"}


def columns():
    return [{"fieldname": fieldname, "label": _(label)} for fieldname, label in COLUMNS]


def debt_balances(acts) -> dict:
    """{act: debt balance in the contract currency} for the acts that keep a debt keyed by the act (by_documents)."""
    if not acts:
        return {}
    rows = frappe.db.sql(
        """select settlement_document, coalesce(sum(amount_currency), 0) from `tabCustomer Settlements`
        where settlement_document_type = %(doctype)s and settlement_document in %(acts)s and settlement_type = 'debt'
        group by settlement_document""",
        {"doctype": DOCTYPE, "acts": tuple(acts)},
    )
    return dict(rows)


def status_of(docstatus, balance=None) -> str:
    """The status label; `balance` is None when the register has no debt of the act (by_contract)."""
    docstatus = cint(docstatus)
    if docstatus == 2:
        return CANCELLED
    if docstatus == 0:
        return DRAFT
    if balance is None:
        return POSTED
    return UNPAID if flt(balance) > EPSILON else PAID


def build_filters(counterparty=None, only_mine=0, extra=None, user=None):
    """Quick filters added to the filters of the list (a dict or a list of [doctype, field, operator, value])."""
    added = {}
    if counterparty:
        added["counterparty"] = counterparty
    if cint(only_mine):
        added["owner"] = user or frappe.session.user
    if isinstance(extra, (list, tuple)):
        return list(extra) + [[DOCTYPE, key, "=", value] for key, value in added.items()]
    return {**(extra or {}), **added}


@frappe.whitelist()
def get_list_data(filters=None, order_by=None, start=0, limit=20, counterparty=None, only_mine=0):
    """Rows of the list, newest first, with the calculated status and its colour."""
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    list_filters = build_filters(counterparty, only_mine, filters)
    data = frappe.get_list(
        DOCTYPE,
        filters=list_filters,
        fields=[
            "name", "posting_date", "posting_time", "counterparty", "document_amount", "customer_order",
            "responsible", "owner", "docstatus", "currency",
        ],
        order_by=order_by or ORDER_BY,
        start=cint(start),
        limit_page_length=cint(limit) or 0,
    )
    balances = debt_balances([row.name for row in data if cint(row.docstatus) == 1])
    for row in data:
        row["status"] = status_of(row.docstatus, balances.get(row.name))
        row["status_color"] = COLORS[row["status"]]
    return {"columns": columns(), "data": data, "indicator": "status_color"}


@frappe.whitelist()
def get_list_settings():
    """Metadata for the client: quick filters, columns, sort and the colours of the statuses."""
    return {
        "quick_filters": ["counterparty", "only_mine"],
        "columns": columns(),
        "sort": ORDER_BY,
        "status_colors": COLORS,
    }


@frappe.whitelist()
def fill_by_order(name=None, doc=None, order=None):
    """Button «Заповнити за замовленням» of the form: fill the rows by `fill_from_order` (PRD-097), return the document."""
    from beeone_app.sales.doctype.service_act.service_act_basis_form import fill_from_order

    act = frappe.get_doc(frappe.parse_json(doc) if isinstance(doc, str) else doc) if doc else frappe.get_doc(DOCTYPE, name)
    order = order or act.get("customer_order")
    if not order:
        frappe.throw(_("Вкажіть замовлення покупця"))
    if act.docstatus != 0:
        frappe.throw(_("Заповнення доступне лише для непроведеного документа"))
    fill_from_order(act, order)
    return act.as_dict()
