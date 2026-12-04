# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Supplier Return: filling on the basis of a Purchase Receipt — А9з (ZAK-039).

Source of truth: docs/закупівлі/повернення-постачальнику.md (А9з, «Документ-підстава», «Введення на підставі»). The balance of a row to
return is: received − already returned (posted returns of the same receipt row) and not more than the stock of the item in the
warehouse; the price, the VAT, the batch and the bin are those of the receipt row (not read again).
"""

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.purchases import pricing

RECEIPT = "Purchase Receipt"
HEADER_FIELDS = (
    "organization",
    "counterparty",
    "contract",
    "warehouse",
    "department",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "responsible",
)
ROW_FIELDS = ("item", "item_variant", "batch", "bin", "uom_doctype", "uom", "conversion_factor", "price", "vat_rate", "row_supplier_order")


def _returned(receipt, number) -> Decimal:
    value = frappe.db.sql(
        'SELECT coalesce(sum(i."qty"), 0) FROM "tabSupplier Return Item" i JOIN "tabSupplier Return" r ON r."name" = i."parent" '
        'WHERE r."base_receipt" = %s AND r."docstatus" = 1 AND i."receipt_row" = %s',
        (receipt, number),
    )
    return Decimal(str(value[0][0] or 0))


def _in_stock(warehouse, item, item_variant, batch) -> Decimal:
    conditions, values = ['"warehouse" = %s', '"item" = %s'], [warehouse, item]
    if item_variant:
        conditions.append('"item_variant" = %s')
        values.append(item_variant)
    if batch:
        conditions.append('"batch" = %s')
        values.append(batch)
    value = frappe.db.sql(f'SELECT coalesce(sum("qty"), 0) FROM "tabStock" WHERE {" AND ".join(conditions)}', values)
    return Decimal(str(value[0][0] or 0))


def remainder_rows(receipt):
    """[(row of the receipt, number of the row, the balance to return in the units of the row)]."""
    result = []
    left_in_stock: dict[tuple, Decimal] = {}
    for number, row in enumerate(receipt.get("inventory") or [], start=1):
        if not row.get("item"):
            continue
        factor = pricing._dec(row.get("conversion_factor") or 1) or Decimal(1)
        key = (row.item, row.get("item_variant") or None, row.get("batch") or None)
        if key not in left_in_stock:
            left_in_stock[key] = _in_stock(receipt.warehouse, *key)
        qty = pricing._dec(row.get("qty")) - _returned(receipt.name, number)
        take = min(qty, left_in_stock[key] / factor)
        if take <= 0:
            continue
        left_in_stock[key] -= take * factor
        result.append((row, number, take))
    return result


def fill_rows(doc, receipt):
    """The rows of the return by А9з; the amounts follow the quantity, the price and the VAT rate stay of the receipt row."""
    rows = []
    for row, number, take in remainder_rows(receipt):
        values = {field: row.get(field) for field in ROW_FIELDS if row.get(field) is not None}
        values.update({"qty": float(take), "receipt_row": number})
        rows.append(values)
    return rows


def apply_header(doc, receipt):
    for field in HEADER_FIELDS:
        if receipt.get(field) is not None:
            doc.set(field, receipt.get(field))


@frappe.whitelist()
def make_from_receipt(source_name):
    """A new Supplier Return (not saved) for the balance of the posted Purchase Receipt."""
    receipt = frappe.get_doc(RECEIPT, source_name)
    if receipt.docstatus != 1:
        frappe.throw(_("Накладна „{0}“ не проведена").format(receipt.name))
    doc = frappe.new_doc("Supplier Return")
    apply_header(doc, receipt)
    doc.operation_kind = "to_supplier"
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.base_receipt = receipt.name
    rows = fill_rows(doc, receipt)
    if not rows:
        frappe.throw(_("За накладною „{0}“ немає залишку для повернення").format(receipt.name))
    for values in rows:
        row = doc.append("inventory", values)
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)
    return doc
