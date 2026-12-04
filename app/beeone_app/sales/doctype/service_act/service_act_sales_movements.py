# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: movements of the register «Продажі» (PRD-094).

Source of truth: docs/продажі/акт-виконаних-робіт.md («Рухи по регістрах › Продажі») and
docs/продажі/регістр-продажі.md. One turnover record per row of «Послуги» (rows with equal dimensions are
collapsed); a row is written when at least one resource is not zero. Money is written in the accounting currency
(`× exchange_rate / exchange_multiplicity`), the quantity in base units (`qty × conversion_factor`);
`amount_currency` is the row `total` in the document currency; the cost is 0 (it comes from the closing of the
month). Cancelling and editing a posted document are done by the platform from the lists returned here.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_registry import movements

DOCTYPE = "Service Act"
TABLE = "services"
SALES = "Sales Register"
ORDERS = "Customer Orders Register"
MOVEMENT_REGISTERS = [SALES, ORDERS]
MONEY = Decimal("0.01")
RESOURCES = ("qty", "amount", "vat_amount", "amount_currency", "discount_amount", "cost")


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def accounting_factor(doc) -> Decimal:
    """Rate of the document to the accounting currency: `exchange_rate / exchange_multiplicity`."""
    return pricing._dec(doc.get("exchange_rate") or 1) / pricing._dec(doc.get("exchange_multiplicity") or 1)


def base_qty(row) -> Decimal:
    return pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)


def service_rows(doc):
    """Rows of «Послуги» with an item."""
    return [row for row in doc.get(TABLE) or [] if row.get("item")]


@movements(SALES)
def sales_movements(doc):
    factor = accounting_factor(doc)
    collapsed: dict = {}
    for row in service_rows(doc):
        total = pricing._dec(row.get("total"))
        vat = pricing._dec(row.get("vat_amount"))
        resources = {
            "qty": base_qty(row),
            "amount": _money((total - vat) * factor),
            "vat_amount": _money(vat * factor),
            "amount_currency": _money(total),
            "discount_amount": _money(pricing._dec(row.get("discount_amount")) * factor),
            "cost": 0,
        }
        if all(Decimal(str(resources[name])) == 0 for name in RESOURCES):
            continue
        dimensions = {
            "organization": doc.get("organization"),
            "sales_document_type": DOCTYPE,
            "sales_document": doc.name,
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "customer_order": row.get("row_order") or None,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": None,
            "warehouse": None,
            "department": doc.get("department"),
            "responsible": doc.get("responsible"),
            "business_line": doc.get("business_line"),
            "discount_card": None,
            "currency": doc.get("currency"),
            "direction": "receipt",
        }
        key = tuple(dimensions.items())
        if key not in collapsed:
            collapsed[key] = {**dimensions, **{name: 0 for name in RESOURCES}}
        record = collapsed[key]
        for name in RESOURCES:
            record[name] = float(Decimal(str(record[name])) + Decimal(str(resources[name])))
    return list(collapsed.values())
