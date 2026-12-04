# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Orders Register: the one place that reads «ordered / shipped / unshipped» and warns about shipping above the order (PRD-154).

Source of truth: docs/продажі/регістр-замовлення-покупців.md (sections «Контроль», «Типові запити»).
`qty` is signed: a receipt (the order) is positive, an expense (a shipment, an act, a closed order) is negative.
The register has no `control_negative`: shipping above the order is only a warning, it never blocks posting.
"""

import frappe
from frappe import _
from frappe.beeone.registers.query import balance_and_turnover, current_balance
from frappe.utils import flt

REGISTER = "Customer Orders Register"
PRECISION = 3


def _balance_rows(organization, customer_order, lock=False):
    """Current balance rows (item, item_variant, qty) of the order, optionally with the row lock."""
    filters = {"organization": organization, "customer_order": customer_order}
    return current_balance(REGISTER, filters=filters, lock=lock, resources=["qty"]) or []


def unshipped_balance(organization, customer_order, item=None, item_variant=None, lock=False) -> float:
    """Current balance of `qty` by (organization, order, item, variant); all items of the order when `item` is empty."""
    rows = _balance_rows(organization, customer_order, lock)
    total = 0.0
    for row in rows:
        if item:
            if row.get("item") != item or (row.get("item_variant") or None) != (item_variant or None):
                continue
        total += flt(row.get("qty"))
    return flt(total, PRECISION)


def unshipped_by_item(organization, customer_order) -> list[dict]:
    """Positive balances of the order by (item, item_variant), to fill a document based on the order."""
    totals: dict = {}
    for row in _balance_rows(organization, customer_order):
        key = (row.get("item"), row.get("item_variant") or None)
        totals[key] = totals.get(key, 0.0) + flt(row.get("qty"))
    return [
        {"item": item, "item_variant": variant, "qty": flt(qty, PRECISION)}
        for (item, variant), qty in totals.items()
        if flt(qty, PRECISION) > 0
    ]


def turnovers(date_from, date_to, filters=None) -> list[dict]:
    """Turnovers of the period by (customer_order, item, item_variant): `ordered_qty` (receipt) and `shipped_qty` (expense).

    `filters` maps dimensions of the register (organization, customer_order, item, item_variant) to a value or a list.
    """
    rows = balance_and_turnover(
        REGISTER,
        date_from,
        date_to,
        filters=filters or None,
        group_by=["customer_order", "item", "item_variant"],
        resources=["qty"],
    )
    result = []
    for row in rows:
        ordered, shipped = flt(row.get("inflow"), PRECISION), flt(row.get("outflow"), PRECISION)
        if not ordered and not shipped:
            continue
        result.append(
            {
                "customer_order": row.get("customer_order"),
                "item": row.get("item"),
                "item_variant": row.get("item_variant"),
                "ordered_qty": ordered,
                "shipped_qty": shipped,
            }
        )
    return result


def shipped_percent(organization, customer_order) -> float:
    """Shipped / ordered × 100 over the whole history of the order, rounded to 0.1; 0 when nothing is ordered."""
    ordered = shipped = 0.0
    rows = frappe.get_all(
        REGISTER,
        filters={"organization": organization, "customer_order": customer_order},
        fields=["qty"],
        limit_page_length=0,
    )
    for row in rows:
        qty = flt(row.get("qty"))
        if qty > 0:
            ordered += qty
        else:
            shipped -= qty
    if not flt(ordered, PRECISION):
        return 0.0
    return flt(shipped / ordered * 100, 1)


def _row_shipped(organization, row):
    """Base quantity the document took from the key: `qty` of the row, else the expense of its registrar in the register."""
    if row.get("qty") is not None:
        return abs(flt(row.get("qty")))
    if not (row.get("registrar_type") and row.get("registrar")):
        return 0.0
    rows = frappe.get_all(
        REGISTER,
        filters={
            "organization": organization,
            "customer_order": row.get("customer_order"),
            "item": row.get("item"),
            "item_variant": row.get("item_variant") or ["is", "not set"],
            "registrar_type": row.get("registrar_type"),
            "registrar": row.get("registrar"),
            "qty": ["<", 0],
        },
        fields=["qty"],
        limit_page_length=0,
    )
    return -sum(flt(r.get("qty")) for r in rows)


def warn_over_shipment(organization, rows) -> list[str]:
    """Warnings for shipment rows whose key is negative after the movements of the document were written.

    `rows`: dicts with `row_no`, `customer_order`, `item`, `item_variant`; the shipped base quantity is `qty` of the row
    (or the expense of `registrar_type`/`registrar` in the register). The text carries the balance before posting
    (positive, or 0 when the order is already shipped in full). Nothing is blocked: the caller shows the texts
    with `frappe.msgprint`. Rows without `customer_order` are ignored.
    """
    keys: dict = {}
    for row in rows or []:
        if not row.get("customer_order"):
            continue
        key = (row.get("customer_order"), row.get("item"), row.get("item_variant") or None)
        keys.setdefault(key, []).append(row)

    warnings = []
    for (order, item, variant), parts in keys.items():
        after = unshipped_balance(organization, order, item, variant, lock=True)
        if after >= 0:
            continue
        shipped = [_row_shipped(organization, r) for r in parts]
        remainder = max(flt(after + sum(shipped), PRECISION), 0.0)
        used = 0.0
        for row, qty in zip(parts, shipped, strict=True):
            used += qty
            if used > remainder or not qty:
                warnings.append(
                    _("Кількість у рядку {0} перевищує залишок за замовленням ({1})").format(
                        row.get("row_no"), _number(remainder)
                    )
                )
    return warnings


def _number(value) -> str:
    from beeone_app.inventory.balances import _number as number

    return number(value)
