# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cost of goods in posting rules (docs/бухоблік/проводки-документів.md, А6).

The cost of an expense row is the amount the document itself wrote to the register «Запаси» at posting (the estimate
before the month closing). Rows of other registrars, such as the closing adjustment, are not read: the final cost is
carried over by the step К1 of the period closing.
"""

from decimal import ROUND_HALF_UP, Decimal

from frappe.beeone.registers.record_set import RecordSet

STOCK = "Stock"
CENT = Decimal("0.01")
QTY_STEP = Decimal("0.001")
_KEY_FIELDS = ("item", "item_variant", "batch")


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _field(row, name):
    if isinstance(row, dict):
        return row.get(name)
    if hasattr(row, "get"):
        return row.get(name)
    return getattr(row, name, None)


def _key(row_key) -> dict:
    """Wanted values of the register dimensions: an item code, or a row / dict with item, item_variant, batch."""
    if isinstance(row_key, str):
        return {"item": row_key}
    return {name: _field(row_key, name) for name in _KEY_FIELDS if _field(row_key, name)}


def _expense_rows(doc, row_key) -> list:
    wanted = _key(row_key)
    rows = []
    for movement in RecordSet(STOCK, doc.doctype, doc.name).read():
        if (_field(movement, "registrar") or doc.name) != doc.name:
            continue
        if any((_field(movement, name) or None) != value for name, value in wanted.items()):
            continue
        # an expense carries a negative quantity (and amount); receipts and quantity-less rows are not an expense
        if _d(_field(movement, "qty")) < 0:
            rows.append(movement)
    return rows


def stock_cost(doc, row_key) -> Decimal:
    """Cost of the expense of the row in the accounting currency, positive; 0.00 when the document wrote no expense for it."""
    total = sum((_d(_field(m, "amount")) for m in _expense_rows(doc, row_key)), Decimal(0))
    return abs(total).quantize(CENT, rounding=ROUND_HALF_UP)


def stock_qty(doc, row_key) -> Decimal:
    """Quantity of the expense of the row in base units, positive; 0 when there is no expense."""
    total = sum((_d(_field(m, "qty")) for m in _expense_rows(doc, row_key)), Decimal(0))
    return abs(total).quantize(QTY_STEP, rounding=ROUND_HALF_UP)
