# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Register «Returnable Packaging» (VZR-031): control of negative balances and the balance on a date.

Read by the packaging return (quantity control, amount of the return), the returnable packaging report and the
reconciliation act of packaging.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core import balances as core_balances

REGISTER = "Returnable Packaging"
KEY_DIMENSIONS = ("organization", "direction", "counterparty", "contract", "item")
RESOURCES = ("quantity", "amount")
QUANTITY_EPSILON = 0.0005
AMOUNT_EPSILON = 0.005


def _number(value):
    """A quantity without extra zeros and with a decimal comma: 12, 2,5."""
    text = f"{flt(value, 3):f}".rstrip("0").rstrip(".")
    return (text or "0").replace(".", ",")


def _rows(movements):
    """The rows of the register: `movements` is either the rows or the dict {register: rows} of the document."""
    if isinstance(movements, dict):
        return movements.get(REGISTER) or []
    return movements or []


def check_packaging(doc, movements):
    """Check the keys (organization, direction, counterparty, contract, item) changed by `doc`.

    Neither `quantity` nor `amount` may go below 0, and nobody may post with a violation. Only keys that the
    document decreases are checked. The register is already written when the check runs, so the balance before
    the document is the balance after it plus the decrease of the document. On cancelling a posting the sign flips.
    """
    unposting = doc.docstatus == 2
    changes = {}
    for row in _rows(movements):
        key = tuple((row.get(d) or None) for d in KEY_DIMENSIONS)
        quantity, amount = changes.get(key, (0.0, 0.0))
        changes[key] = (quantity + flt(row.get("quantity")), amount + flt(row.get("amount")))

    for values, (quantity, amount) in changes.items():
        if unposting:
            quantity, amount = -quantity, -amount
        if quantity >= 0 and amount >= 0:
            continue
        key = dict(zip(KEY_DIMENSIONS, values, strict=True))
        after = core_balances.exact_balance(REGISTER, KEY_DIMENSIONS, key, RESOURCES, lock=True)
        if after["quantity"] >= -QUANTITY_EPSILON and after["amount"] >= -AMOUNT_EPSILON:
            continue
        returned = max(-quantity, 0.0)
        frappe.throw(
            _("Тару {0} повертають у кількості {1}, а в контрагента {2}: {3}").format(
                frappe.db.get_value("Item", key["item"], "item_name") or key["item"],
                _number(returned),
                frappe.db.get_value("Counterparty", key["counterparty"], "counterparty_name") or key["counterparty"],
                _number(after["quantity"] + returned),
            ),
            frappe.ValidationError,
        )


def balance(counterparty, item, at=None, organization=None, direction=None, contract=None):
    """Balance of the packaging `item` at `counterparty` on the end of day `at` (today when empty).

    Returns {"quantity", "amount"} summed over the dimensions that are not given.
    """
    filters = {"counterparty": counterparty, "item": item}
    for fieldname, value in (("organization", organization), ("direction", direction), ("contract", contract)):
        if value:
            filters[fieldname] = value
    rows = balances(at=at, filters=filters, group_by=[])
    return {f: flt(sum(flt(r.get(f)) for r in rows), 3 if f == "quantity" else 2) for f in RESOURCES}


def balances(at=None, filters=None, group_by=None):
    """Balances of the register on the end of day `at` grouped by `group_by` (all dimensions when None)."""
    from frappe.beeone.registers.query import balance as register_balance

    return register_balance(REGISTER, at=at, filters=filters, group_by=group_by, resources=list(RESOURCES))
