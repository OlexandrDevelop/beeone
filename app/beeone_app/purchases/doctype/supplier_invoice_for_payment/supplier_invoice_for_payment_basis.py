# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Supplier Invoice for Payment: filling on the basis of a Supplier Order (ZAK-009).

Source of truth: docs/закупівлі/рахунок-постачальника.md («Алгоритми», «Введення на підставі»): the header and the rows with the prices
and the amounts are copied from the order; the invoice records the prices of the supplier as received, so they are not read again.
"""

import frappe
from frappe import _
from frappe.utils import add_days, nowdate

ORDER = "Supplier Order"
HEADER_FIELDS = (
    "organization",
    "counterparty",
    "contract",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "responsible",
)
ROW_FIELDS = (
    "item",
    "item_variant",
    "qty",
    "uom_doctype",
    "uom",
    "conversion_factor",
    "price",
    "amount",
    "vat_rate",
    "vat_amount",
    "total",
    "content",
)


def row_values(order):
    return [{field: row.get(field) for field in ROW_FIELDS if row.get(field) is not None} for row in order.get("inventory") or [] if row.get("item")]


def due_date(contract, day=None):
    days = frappe.db.get_value("Counterparty Contract", contract, "payment_term_days") if contract else None
    return add_days(day or nowdate(), int(days or 0))


@frappe.whitelist()
def make_from_supplier_order(source_name):
    """A new Supplier Invoice for Payment (not saved) for the posted Supplier Order."""
    order = frappe.get_doc(ORDER, source_name)
    state = frappe.db.get_value("Supplier Order State", order.order_state, "state_group") if order.get("order_state") else None
    if state == "canceled":
        frappe.throw(_("Замовлення у стані „Скасоване“: введення на підставі недоступне"))
    doc = frappe.new_doc("Supplier Invoice for Payment")
    for field in HEADER_FIELDS:
        if order.get(field) is not None:
            doc.set(field, order.get(field))
    doc.posting_date = nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.supplier_date = doc.posting_date
    doc.supplier_order = order.name
    doc.due_date = due_date(order.get("contract"))
    for values in row_values(order):
        doc.append("inventory", values)
    doc.document_amount = sum(float(row.get("total") or 0) for row in doc.inventory)
    doc.vat_amount = sum(float(row.get("vat_amount") or 0) for row in doc.inventory)
    return doc
