# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: create on the basis — Sales Invoice for Payment, Sales Shipment, Service Act (PRD-034).

Source of truth: docs/продажі/замовлення-покупця.md (sections «Введення на підставі», «Замовлення-наряд»).
The invoice takes every priced row; the shipment takes the unshipped remainder of stock rows (own materials of a work
order) and the act the unfulfilled remainder of service rows (works of a work order). The remainder is read from the
register «Customer Orders Register» (base units) and given back in the unit of the row. Prices, discounts and VAT rates
come from the order and are not read again.
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.sales.doctype.customer_order import customer_order_orders_movements as movements
from beeone_app.sales.doctype.customer_order import pricing

ORDER = "Customer Order"
INVOICE = "Sales Invoice for Payment"
SHIPMENT = "Sales Shipment"
ACT = "Service Act"

HEADER = (
    "organization",
    "counterparty",
    "contract",
    "price_type",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "discount_type",
    "department",
)
ROW_FIELDS = (
    "item",
    "item_variant",
    "uom_doctype",
    "uom",
    "conversion_factor",
    "price",
    "discount_percent",
    "vat_rate",
    "content",
)


def _order(source_name):
    order = frappe.get_doc(ORDER, source_name)
    if movements.state_group(order) == "canceled":
        frappe.throw("Замовлення у стані „Скасоване“: введення на підставі недоступне")
    return order


def _employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "deletion_mark": 0}, "name")


def _new(target, order, extra=()):
    doc = frappe.new_doc(target)
    for field in HEADER + tuple(extra):
        if order.get(field) is not None and frappe.get_meta(target).has_field(field):
            doc.set(field, order.get(field))
    doc.customer_order = order.name
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.responsible = _employee()
    doc.owner = frappe.session.user
    # the order has no business line: the constant «Основний напрям діяльності» (docs/продажі/видаткова-накладна.md:272)
    if frappe.get_meta(target).has_field("business_line") and not doc.get("business_line"):
        doc.business_line = get_setting("default_business_line")
    return doc


def _copy_row(source, qty=None):
    row = {field: source.get(field) for field in ROW_FIELDS if source.get(field) is not None}
    row["qty"] = source.qty if qty is None else qty
    return row


def _finish(doc, table, order, row_order=False):
    for row in doc.get(table):
        if row_order:
            row.row_order = order.name
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (table,))
    return doc


def _remainder_rows(order, rows, item_types):
    """[(row, qty in the unit of the row)] of rows of `item_types` with a remainder in the register."""
    pool = movements.ordered(order)
    for key, qty in movements.shipped(order).items():
        pool[key] = pool.get(key, Decimal(0)) - qty
    result = []
    for row in rows:
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") not in item_types:
            continue
        key = (row.item, row.get("item_variant") or None)
        base = movements._base_qty(row)
        take = min(base, max(pool.get(key, Decimal(0)), Decimal(0)))
        if take <= 0:
            continue
        pool[key] = pool[key] - take
        factor = pricing._dec(row.get("conversion_factor") or 1) or Decimal(1)
        result.append((row, float(take / factor)))
    return result


def _own_materials(order):
    return [row for row in order.get("materials") or [] if row.get("source_kind") == "own"]


@frappe.whitelist()
def make_sales_invoice(source_name):
    order = _order(source_name)
    from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_basis import fill_rows

    doc = _new(INVOICE, order, ("bank_account", "discount_card"))
    # the goods go to «Товари» of the invoice, the services and works to «Послуги» (T-2760)
    rows = pricing.sale_rows(order)
    if order.operation_kind == "work_order":
        rows = list(order.get("works") or []) + _own_materials(order)
    fill_rows(doc, [_copy_row(row) for row in rows])
    for row in pricing.sale_rows(doc):
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)
    return doc


@frappe.whitelist()
def make_sales_shipment(source_name):
    order = _order(source_name)
    work_order = order.operation_kind == "work_order"
    rows = _own_materials(order) if work_order else list(order.get("inventory") or [])
    found = _remainder_rows(order, rows, ("stock",))
    if not found:
        frappe.throw(f"За замовленням „{order.name}“ немає невідвантажених рядків")
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_basis import fill_from_order

    doc = _new(SHIPMENT, order, ("bank_account", "discount_card"))
    doc.operation_kind = "sale"
    # the rows are the remainder of the order as in «Заповнити за замовленням» (owner of the stock, bin, recounted sums)
    fill_from_order(doc, order)
    return doc


@frappe.whitelist()
def make_service_act(source_name):
    order = _order(source_name)
    rows = list(order.get("works") or []) if order.operation_kind == "work_order" else pricing.sale_rows(order)
    found = _remainder_rows(order, rows, ("service",))
    if not found:
        frappe.throw(f"За замовленням „{order.name}“ немає невиконаних рядків")
    doc = _new(ACT, order)
    for row, qty in found:
        doc.append("services", _copy_row(row, qty))
    return _finish(doc, "services", order, row_order=True)
