# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Return: fill the «Запаси» table by the base shipment — algorithm А9 (PRD-112).

Source of truth: docs/продажі/повернення-від-покупця.md (А9, «Поведінка полів › ТЧ «Запаси»»).
A row takes item, variant, batch, bin, unit, VAT rate and order from the shipment row without reading the price list;
the price is `amount / qty` of the shipment row (already after the discount); the quantity is the shipped one minus the
quantity returned by the other posted returns on the same shipment row. For a return from a commission agent only the
balance of the register «Запаси на комісії» is returned, without price and VAT.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

from beeone_app.core import forms
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Customer Return"
ROW_DOCTYPE = "Customer Return Inventory"
BASE_DOCTYPE = "Sales Shipment"
TABLE = "inventory"
SERIALS = "serial_numbers"
COMMISSION = "from_commission_agent"
OWN = "own"
STOCK_ITEM_TYPE = "stock"
QTY_STEP = Decimal("0.001")
CLEAR_QUESTION = "Табличну частину буде очищено. Продовжити?"
NO_BASE = "Спочатку вкажіть документ-підставу"
ALL_RETURNED = "За накладною „{0}“ усе вже повернено"


def _rows(doc):
    return list(pricing._get(doc, TABLE, []) or [])


def _qty(value) -> float:
    return float(pricing._dec(value).quantize(QTY_STEP, rounding=ROUND_HALF_UP))


def _dimension(conditions, values, key, value):
    if value in (None, ""):
        conditions.append(f"(`{key}` IS NULL OR `{key}` = '')")
    else:
        conditions.append(f"`{key}` = %({key})s")
        values[key] = value


def _exclude_own(doc, conditions, values):
    """Rows of the register written by this document itself are not counted."""
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.get("name"), own_type=DOCTYPE)


def returned_base_qty(doc, base, shipment_row) -> Decimal:
    """Σ `qty × conversion_factor` of the posted returns on the shipment row, without the document itself."""
    values = {"base": base, "row": shipment_row, "own": doc.get("name") or ""}
    found = frappe.db.sql(
        f"select coalesce(sum(i.qty * coalesce(nullif(i.conversion_factor, 0), 1)), 0) "
        f"from `tab{ROW_DOCTYPE}` i join `tab{DOCTYPE}` r on r.name = i.parent "
        f"where r.docstatus = 1 and r.base_shipment = %(base)s and i.shipment_row = %(row)s and r.name != %(own)s",
        values,
    )
    return pricing._dec(found[0][0]) if found else Decimal(0)


def commission_balance(doc, row) -> Decimal:
    """Balance «передані комісіонеру, у наявності» of the position (base units), without this document's rows."""
    conditions = [
        "`organization` = %(organization)s",
        "`kind` = 'transferred'",
        "`state` = 'on_hand'",
        "`item` = %(item)s",
    ]
    values = {"organization": doc.get("organization"), "item": row.get("item")}
    _dimension(conditions, values, "counterparty", doc.get("counterparty"))
    _dimension(conditions, values, "contract", doc.get("contract"))
    _dimension(conditions, values, "item_variant", row.get("item_variant"))
    if row.get("batch"):
        _dimension(conditions, values, "batch", row.get("batch"))
    _exclude_own(doc, conditions, values)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0) from `tabConsignment Stock` where {' and '.join(conditions)}", values
    )
    return pricing._dec(found[0][0]) if found else Decimal(0)


def still_shipped_serials(doc, base, base_row_no):
    """Serial numbers of the base row whose state in the register «Серійні номери в запасах» is still «Відвантажено»."""
    numbers = frappe.get_all(
        "Sales Shipment Serial Number",
        filters={"parent": base, "parenttype": BASE_DOCTYPE, "inventory_row": base_row_no},
        pluck="serial_number",
        order_by="idx asc",
    )
    found = []
    for number in numbers:
        conditions = ["`serial_number` = %(number)s", "`state` = 'shipped'"]
        values = {"number": number}
        _exclude_own(doc, conditions, values)
        balance = frappe.db.sql(
            f"select coalesce(sum(`qty`), 0) from `tabSerial Numbers Stock` where {' and '.join(conditions)}", values
        )
        if balance and pricing._dec(balance[0][0]) > 0:
            found.append(number)
    return found


def _base_rows(base):
    """[(number, row)] of the own stock rows of the base shipment."""
    rows = []
    for no, row in enumerate(frappe.get_doc(BASE_DOCTYPE, base).get(TABLE) or [], start=1):
        if (row.get("stock_owner") or OWN) != OWN:
            continue
        if frappe.db.get_value("Item", row.item, "item_type") != STOCK_ITEM_TYPE:
            continue
        rows.append((no, row))
    return rows


def _confirm_clear(doc):
    if _rows(doc):
        forms.confirm(CLEAR_QUESTION)


def fill_from_shipment(doc):
    """А9: replace the rows of «Запаси» by the not yet returned part of the base shipment."""
    base = pricing._get(doc, "base_shipment")
    if not base:
        frappe.throw(_(NO_BASE))
    commission = pricing._get(doc, "operation_kind") == COMMISSION
    _confirm_clear(doc)

    built = []
    allotted: dict = {}  # commission: the balance already given to the previous rows of the same position
    for no, source in _base_rows(base):
        factor = pricing._dec(source.get("conversion_factor") or 1) or Decimal(1)
        remainder = pricing._dec(source.get("qty")) * factor - returned_base_qty(doc, base, no)
        if commission:
            key = (source.item, source.get("item_variant") or None, source.get("batch") or None)
            free = commission_balance(doc, source) - allotted.get(key, Decimal(0))
            remainder = min(remainder, free)
            allotted[key] = allotted.get(key, Decimal(0)) + max(remainder, Decimal(0))
        if remainder <= 0:
            continue
        values = {
            "item": source.item,
            "item_variant": source.get("item_variant"),
            "batch": source.get("batch"),
            "bin": source.get("bin"),
            "uom_doctype": source.get("uom_doctype"),
            "uom": source.get("uom"),
            "conversion_factor": float(factor),
            "row_order": source.get("row_order"),
            "shipment_row": no,
            "qty": _qty(remainder / factor),
        }
        if not commission:
            values["vat_rate"] = source.get("vat_rate")
            source_qty = pricing._dec(source.get("qty"))
            values["price"] = (
                float(pricing._round2(pricing._dec(source.get("amount")) / source_qty)) if source_qty else 0.0
            )
        built.append((no, values))

    if not built:
        frappe.throw(_(ALL_RETURNED).format(base))

    _set_rows(doc, TABLE, [values for _no, values in built])
    _set_rows(doc, SERIALS, [])
    if not commission:
        serial_rows = []
        for index, (no, _values) in enumerate(built, start=1):
            serial_rows += [
                {"inventory_row": index, "serial_number": number} for number in still_shipped_serials(doc, base, no)
            ]
        _set_rows(doc, SERIALS, serial_rows)
    for row in _rows(doc):
        pricing.recalc_row(doc, row)
    pricing.renumber(doc)
    pricing.recalc_totals(doc, (TABLE,))
    return doc


def _set_rows(doc, table, rows):
    if hasattr(doc, "set") and callable(doc.set):
        doc.set(table, [])
        for values in rows:
            doc.append(table, values)
    else:
        doc[table] = [dict(values) for values in rows]


@frappe.whitelist()
def fill_from_shipment_command(doc, confirmed=None):
    """Form command «Заповнити за накладною»; asks to confirm the clearing of a non-empty table."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    document = frappe.get_doc(doc) if not isinstance(doc, frappe.model.document.Document) else doc
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []
    try:
        fill_from_shipment(document)
    finally:
        forms._CONFIRMED_CONTEXT = previous
    return document
