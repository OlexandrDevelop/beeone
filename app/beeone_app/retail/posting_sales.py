# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt: movements of the registers «Серійні номери в запасах» (expense) and «Продажі» (turnover) (ROZ-084).

Source of truth: docs/роздріб/чек.md (Рухи по регістрах › Серійні номери, Продажі), docs/склад/регістр-серійні-номери.md
and docs/продажі/регістр-продажі.md. Movements exist only for the statuses «Фіскалізовано» and «Очікує відправки».
The quantity is in base units (`qty × conversion_factor`).

Serial numbers: every number of the table leaves the state «На складі» (expense) and enters the state «Відвантажено»
(receipt, «продано покупцю»), as the register document describes a change of state; the bin is empty.
Sales: one record per row of a stock item or a service. The price includes VAT, so `amount` is the row amount without
VAT after the discount (`amount − vat_amount`), the discount is a separate resource, `amount_currency` is the row total,
the cost is 0 (the closing of the month sets it).
A set (ROZ-088) gets one record per component: `amount`, `vat_amount`, `amount_currency`, `discount_amount` of the
row are split by `cost_share` of the components, or, when they are not set, in proportion to the component prices of the receipt
price type (price × quantity); the rounding remainder goes to the last component; `qty` is the component quantity in
base units. The receipt is in the national currency: no rate conversion.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.retail import posting_stock, pricing_adapter

DOCTYPE = "POS Receipt"
TABLE = "inventory"
SERIALS = "serial_numbers"
SERIAL_STOCK = "Serial Numbers Stock"
SALES = "Sales Register"
MOVEMENT_REGISTERS = [SERIAL_STOCK, SALES]
SALE_ITEM_TYPES = ("stock", "service")
MONEY = Decimal("0.01")


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def _responsible(doc):
    """The employee of the cashier (empty when the user has no employee)."""
    cashier = doc.get("cashier")
    return (frappe.db.get_value("Employee", {"user": cashier}, "name") if cashier else None) or None


def _shares(doc, expanded) -> list[Decimal]:
    """Shares (sum 1) of the components in the amount of a set: `cost_share`, else by the prices of the price type."""
    components = [c for c, *_ in expanded]
    weights = [_dec(c.cost_share) for c in components]
    if not any(weights):
        weights = []
        for c, item, variant, _qty in expanded:
            price = pricing_adapter.get_price(doc.get("price_type"), item, variant, c.uom, doc.get("posting_date"))
            weights.append(_dec(price) * _dec(c.qty))
    total = sum(weights)
    if total <= 0:
        return [Decimal(1) / len(weights)] * len(weights)
    return [weight / total for weight in weights]


def _split(total: Decimal, shares) -> list[Decimal]:
    """Parts of the total by the shares rounded to money; the remainder is on the last part."""
    parts = [(total * share).quantize(MONEY, rounding=ROUND_HALF_UP) for share in shares[:-1]]
    return parts + [total.quantize(MONEY, rounding=ROUND_HALF_UP) - sum(parts)]


def serial_rows(doc) -> list[dict]:
    rows = []
    for number in doc.get(SERIALS) or []:
        if not number.get("serial_number"):
            continue
        base = {
            "organization": doc.get("organization"),
            "serial_number": number.serial_number,
            "warehouse": doc.get("warehouse"),
            "bin": None,
            "line_no": int(number.get("inventory_row") or 0),
        }
        rows.append({**base, "state": "in_stock", "qty": -1, "direction": "expense"})
        rows.append({**base, "state": "shipped", "qty": 1, "direction": "receipt"})
    return rows


def sales_rows(doc) -> list[dict]:
    rows = []
    responsible = _responsible(doc)
    includes_vat = doc.get("amount_includes_vat")
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item"):
            continue
        item_type = frappe.db.get_value("Item", row.item, "item_type")
        vat = _dec(row.get("vat_amount"))
        amount = _dec(row.get("amount")) - (vat if includes_vat else 0)
        total = _dec(row.get("total"))
        discount = _dec(row.get("discount_amount"))
        if item_type == "bundle":
            expanded = posting_stock.expand_row(row)
            if expanded[0][0] is None:
                continue
            shares = _shares(doc, expanded)
            splits = [_split(value, shares) for value in (amount, vat, total, discount)]
            parts = list(zip(*splits, strict=True))
            lines = [
                (item, variant, qty, *part)
                for (_c, item, variant, qty), part in zip(expanded, parts, strict=True)
                if frappe.db.get_value("Item", item, "item_type") in SALE_ITEM_TYPES
            ]
        elif item_type in SALE_ITEM_TYPES:
            money = (Decimal(str(_money(value))) for value in (amount, vat, total, discount))
            lines = [(row.item, row.get("item_variant") or None, posting_stock._base_qty(row), *money)]
        else:
            continue
        for item, variant, qty, line_amount, line_vat, line_total, line_discount in lines:
            rows.append(
                {
                    "organization": doc.get("organization"),
                    "sales_document_type": DOCTYPE,
                    "sales_document": doc.name,
                    "counterparty": doc.get("counterparty"),
                    "contract": doc.get("contract"),
                    "customer_order": None,
                    "item": item,
                    "item_variant": variant,
                    "batch": None if item != row.item else row.get("batch") or None,
                    "warehouse": doc.get("warehouse"),
                    "department": None,
                    "responsible": responsible,
                    "business_line": doc.get("business_line"),
                    "discount_card": doc.get("discount_card"),
                    "currency": doc.get("currency"),
                    "qty": float(qty),
                    "amount": float(line_amount),
                    "vat_amount": float(line_vat),
                    "amount_currency": float(line_total),
                    "discount_amount": float(line_discount),
                    "cost": 0,
                    "direction": "receipt",
                    "line_no": no,
                }
            )
    return rows


def collect(doc) -> dict[str, list[dict]]:
    """Movements of the serial and sales registers; empty unless the receipt is fiscalized (or waits for sending)."""
    if not posting_stock.applies(doc):
        return {}
    return {SERIAL_STOCK: serial_rows(doc), SALES: sales_rows(doc)}
