# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Supplier Order: filling on the basis of a Customer Order — А5з (ZAK-007).

Source of truth: docs/закупівлі/замовлення-постачальнику.md (А5з, «Введення на підставі»). For every stock row of the
customer order the quantity that is missing is taken: `max(0, qty of the order − reserve − expected receipts by the
register «Замовлення постачальникам» for this order)`; `row_customer_order` is the order; the supplier is the main
supplier of the item (`default_supplier`, when the catalog has the field). Rows of another supplier are left out: a
document has one supplier.
"""

from decimal import Decimal

import frappe

from beeone_app.purchases import form_common as common
from beeone_app.purchases import pricing

CUSTOMER_ORDER = "Customer Order"


def _expected(order, item, variant) -> Decimal:
    """Expected receipts for the customer order: the balance of the register «Замовлення постачальникам» of the key."""
    rows = frappe.db.sql(
        'SELECT coalesce(sum("qty"), 0) FROM "tabSupplier Orders Register" '
        'WHERE "customer_order" = %s AND "item" = %s AND coalesce("item_variant", \'\') = %s',
        (order, item, variant or ""),
    )
    return Decimal(str(rows[0][0] or 0))


def _default_supplier(item):
    if not frappe.get_meta("Item").has_field("default_supplier"):
        return None
    return frappe.db.get_value("Item", item, "default_supplier")


def need_rows(order):
    """[(row, shortage in base units, supplier)] of the stock rows of the customer order with a shortage (А5з)."""
    rows = []
    taken: dict = {}
    for row in order.get("inventory") or []:
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") != "stock":
            continue
        factor = pricing._dec(row.get("conversion_factor") or 1) or Decimal(1)
        key = (row.item, row.get("item_variant") or None)
        # the expected receipts cover the rows of the same item one after another
        if key not in taken:
            taken[key] = _expected(order.name, row.item, row.get("item_variant"))
        want = pricing._dec(row.get("qty")) * factor - pricing._dec(row.get("reserve")) * factor
        covered = min(max(taken[key], Decimal(0)), max(want, Decimal(0)))
        taken[key] -= covered
        shortage = max(want - covered, Decimal(0))
        if shortage > 0:
            rows.append((row, shortage, _default_supplier(row.item)))
    return rows


@frappe.whitelist()
def make_from_customer_order(source_name):
    """A new Supplier Order (not saved) for the shortage of the posted Customer Order."""
    order = frappe.get_doc(CUSTOMER_ORDER, source_name)
    state = frappe.db.get_value("Customer Order State", order.order_state, "state_group") if order.get("order_state") else None
    if state == "canceled":
        frappe.throw("Замовлення у стані „Скасоване“: введення на підставі недоступне")
    needs = need_rows(order)
    if not needs:
        frappe.throw(f"За замовленням „{order.name}“ немає нестачі запасів")
    doc = frappe.new_doc("Supplier Order")
    for field in ("organization", "currency", "exchange_rate", "exchange_multiplicity", "department"):
        if order.get(field) is not None:
            doc.set(field, order.get(field))
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.customer_order = order.name
    doc.receipt_warehouse = order.get("reserve_warehouse")
    doc.responsible = frappe.db.get_value("Employee", {"user": frappe.session.user, "deletion_mark": 0}, "name")
    doc.order_state = common.setting("new_supplier_order_state")
    doc.receipt_date = doc.posting_date
    supplier = next((s for _row, _qty, s in needs if s), None)
    doc.counterparty = supplier
    doc.contract = common.main_contract(doc.organization, supplier)
    if doc.contract:
        common.fill_from_contract(doc)
    if supplier and not doc.counterparty_price_type:
        common.default_price_type(doc)
    for row, shortage, row_supplier in needs:
        if row_supplier and row_supplier != supplier:
            continue
        factor = pricing._dec(row.get("conversion_factor") or 1) or Decimal(1)
        new = doc.append(
            "inventory",
            {
                "item": row.item,
                "item_variant": row.get("item_variant"),
                "uom_doctype": row.get("uom_doctype") or "UOM",
                "uom": row.get("uom"),
                "conversion_factor": float(factor),
                "qty": float(shortage / factor),
                "row_customer_order": order.name,
                "row_receipt_date": doc.receipt_date,
                "vat_rate": frappe.db.get_value("Item", row.item, "vat_rate"),
            },
        )
        price, _warning = pricing.price_for_row(doc, new)
        new.price = price
        pricing.recalc_row(doc, new)
    pricing.recalc_totals(doc)
    return doc
