# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purchase Receipt: filling on the basis of a Supplier Order — А6з (ZAK-027).

Source of truth: docs/закупівлі/прибуткова-накладна.md (А6з, «Введення на підставі»). The rows of the order are taken by the
balance of the register «Замовлення постачальникам» (ordered − received): `qty` = the balance, the prices and the VAT are
those of the order row (not read again), `row_customer_order` is the one of the order row, the warehouse is the warehouse of
receipt of the order. The service rows of the order go to the table «Витрати».
"""

from decimal import Decimal

import frappe

from hivefirm.purchases import pricing

ORDER = "Supplier Order"
EXPENSE_ITEM = "other_expenses"
HEADER_FIELDS = (
    "organization",
    "counterparty",
    "contract",
    "counterparty_price_type",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "department",
    "responsible",
)


def _balances(order) -> dict:
    """{(item, variant, customer order): the balance of the register for the order}."""
    rows = frappe.db.sql(
        'SELECT "item", "item_variant", "customer_order", sum("qty") FROM "tabSupplier Orders Register" '
        'WHERE "supplier_order" = %s GROUP BY "item", "item_variant", "customer_order"',
        (order,),
    )
    return {(item, variant or None, customer_order or None): Decimal(str(qty or 0)) for item, variant, customer_order, qty in rows}


def remainder_rows(order):
    """[(order row, remainder in base units)] of the order rows with an unreceived balance, in the order of the rows."""
    left = _balances(order.name)
    result = []
    for row in order.get("inventory") or []:
        if not row.get("item"):
            continue
        key = (row.item, row.get("item_variant") or None, row.get("row_customer_order") or None)
        available = left.get(key, Decimal(0))
        ordered = pricing._dec(row.get("qty")) * (pricing._dec(row.get("conversion_factor") or 1) or Decimal(1))
        take = min(available, ordered)
        if take <= 0:
            continue
        left[key] = available - take
        result.append((row, take))
    return result


@frappe.whitelist()
def make_from_supplier_order(source_name):
    """A new Purchase Receipt (not saved) for the unreceived balance of the Supplier Order (А6з)."""
    order = frappe.get_doc(ORDER, source_name)
    state = frappe.db.get_value("Supplier Order State", order.order_state, "state_group") if order.get("order_state") else None
    if state == "canceled":
        frappe.throw("Замовлення у стані „Скасоване“: введення на підставі недоступне")
    remainders = remainder_rows(order)
    if not remainders:
        frappe.throw(f"За замовленням „{order.name}“ немає неотриманого залишку")
    doc = frappe.new_doc("Purchase Receipt")
    for field in HEADER_FIELDS:
        if order.get(field) is not None:
            doc.set(field, order.get(field))
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.operation_kind = "from_supplier"
    doc.supplier_order = order.name
    doc.warehouse = order.get("receipt_warehouse")
    # the supplier document is entered by the user: the date and the number of the basis are not carried
    doc.supplier_number = None
    doc.supplier_date = None
    expense_item = frappe.db.get_value("Income Expense Item", {"predefined_id": EXPENSE_ITEM}, "name")
    for row, take in remainders:
        factor = pricing._dec(row.get("conversion_factor") or 1) or Decimal(1)
        values = {
            "qty": float(take / factor),
            "price": row.get("price"),
            "amount": row.get("amount"),
            "vat_rate": row.get("vat_rate"),
            "vat_amount": row.get("vat_amount"),
            "total": row.get("total"),
            "content": row.get("content"),
        }
        if frappe.db.get_value("Item", row.item, "item_type") == "service":
            doc.append("expenses", {"expense_item": row.item, "income_expense_item": expense_item, **values})
        else:
            doc.append(
                "inventory",
                {
                    "item": row.item,
                    "item_variant": row.get("item_variant"),
                    "uom_doctype": row.get("uom_doctype") or "UOM",
                    "uom": row.get("uom"),
                    "conversion_factor": float(factor),
                    "row_supplier_order": order.name,
                    "row_customer_order": row.get("row_customer_order"),
                    **values,
                },
            )
    # the prices of the order rows stay; only the amounts of the rows follow the taken quantity (А2з)
    for table in ("inventory", "expenses"):
        for row in doc.get(table) or []:
            qty = pricing._dec(row.qty)
            ordered = next((r for r in order.inventory if r.item == (row.get("item") or row.get("expense_item"))), None)
            if ordered and qty != pricing._dec(ordered.qty):
                pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, ("inventory", "expenses", "assets"))
    return doc

