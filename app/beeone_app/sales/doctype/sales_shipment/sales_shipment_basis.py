# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: fill by the Customer Order (A6), command «Заповнити за замовленням», create from an Event (PRD-071).

Source of truth: docs/продажі/видаткова-накладна.md (A6, «Введення на підставі», «Форми»).
The rows take the unshipped remainder of the order from the register «Customer Orders Register» in the unit of the order
row; prices, discounts and VAT come from the order and are not read again (no A1). The path «Customer Order → Sales
Shipment» of PRD-034 uses the same remainder rules (`customer_order_basis`).
"""

import frappe

from beeone_app.core import forms
from beeone_app.sales.doctype.customer_order import customer_order_basis as order_basis
from beeone_app.sales.doctype.customer_order import pricing

SHIPMENT = "Sales Shipment"
ORDER = "Customer Order"
ROW_TABLE = "inventory"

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
    "discount_card",
    "bank_account",
    "business_line",
    "department",
)
ROW_FIELDS = order_basis.ROW_FIELDS + ("batch",)


def _default_bin(warehouse):
    """The default bin of a warehouse that keeps address storage; None otherwise."""
    if not warehouse or not frappe.db.get_value("Business Unit", warehouse, "use_bins"):
        return None
    return frappe.db.get_value("Storage Bin", {"warehouse": warehouse, "is_default": 1, "deletion_mark": 0}, "name")


def fill_from_order(shipment, order):
    """A6: replace the rows of «Запаси» by the unshipped remainder of `order` and take the header from it."""
    if isinstance(order, str):
        order = order_basis._order(order)
    elif order_basis.movements.state_group(order) == "canceled":
        frappe.throw("Замовлення у стані „Скасоване“: введення на підставі недоступне")
    work_order = order.get("operation_kind") == "work_order"
    rows = order_basis._own_materials(order) if work_order else list(order.get(ROW_TABLE) or [])
    found = order_basis._remainder_rows(order, rows, ("stock",))
    if not found:
        frappe.throw(f"За замовленням „{order.name}“ немає невідвантажених рядків")

    for field in HEADER:
        value = order.get(field)
        if value is not None and frappe.get_meta(SHIPMENT).has_field(field):
            shipment.set(field, value)
    shipment.customer_order = order.name
    shipment.operation_kind = "sale"
    shipment.warehouse = order.get("reserve_warehouse")

    # the detail of automatic discounts is recounted, not copied
    shipment.set("auto_discount_detail", [])
    shipment.set(ROW_TABLE, [])
    bin_ = _default_bin(shipment.warehouse)
    for row, qty in found:
        values = {field: row.get(field) for field in ROW_FIELDS if row.get(field) is not None}
        values.update(qty=qty, row_order=order.name, stock_owner="own")
        if bin_:
            values["bin"] = bin_
        shipment.append(ROW_TABLE, values)
    for row in shipment.get(ROW_TABLE):
        pricing.recalc_row(shipment, row)
    pricing.recalc_totals(shipment, (ROW_TABLE,))
    return shipment


@frappe.whitelist()
def fill_from_order_command(doc, confirmed=None):
    """Form command «Заповнити за замовленням»: needs `customer_order`; asks to confirm an overwrite of the rows."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    shipment = frappe.get_doc(doc) if not isinstance(doc, frappe.model.document.Document) else doc
    if not shipment.get("customer_order"):
        frappe.throw("Не заповнено поле „Замовлення покупця“")
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []
    try:
        if shipment.get(ROW_TABLE):
            forms.confirm("Табличну частину буде перезаповнено. Продовжити?")
    finally:
        forms._CONFIRMED_CONTEXT = previous
    fill_from_order(shipment, shipment.customer_order)
    return shipment


def _main_customer_contract(counterparty):
    """The main contract «З покупцем» of the counterparty.

    `Counterparty.main_contract` is not in the structure yet (docs/контрагенти/договори-контрагентів.md): until it
    appears, the only live contract of the kind is taken; with several of them the contract stays empty.
    """
    if not counterparty:
        return None
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        contract = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if contract and frappe.db.get_value("Counterparty Contract", contract, "contract_kind") == "with_customer":
            return contract
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": counterparty, "contract_kind": "with_customer", "deletion_mark": 0},
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


@frappe.whitelist()
def make_sales_shipment_from_event(source_name):
    """Create on the basis of an Event: the counterparty of the event and its main contract «З покупцем»."""
    event = frappe.get_doc("CRM Event", source_name)
    doc = frappe.new_doc(SHIPMENT)
    doc.operation_kind = "sale"
    doc.counterparty = event.get("counterparty")
    doc.contract = _main_customer_contract(doc.counterparty)
    for handler in forms.registry.get_on_create(SHIPMENT):
        handler(doc)
    return doc
