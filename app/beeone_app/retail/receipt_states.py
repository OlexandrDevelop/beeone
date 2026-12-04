# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt states and commands (ROZ-082).

Source of truth: docs/роздріб/чек.md, «Поведінка полів › Статус чека» and «Статуси».
The machine is in `beeone_app.retail.platform.STATUS_MACHINES`; provider calls are ROZ-080,
the return posting is ROZ-110, the manager PIN is ROZ-306.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.retail.platform import STATUS_MACHINES

DOCTYPE = "POS Receipt"
FIELD = "receipt_status"
HEAD_ROLE = "Керівник"
CASHIER_ROLE = "Касир"
EDITABLE_STATUSES = ("draft", "awaiting_payment")
CANCELLABLE_STATUSES = ("draft", "awaiting_payment")

INVALID_TRANSITION = "Недозволений перехід статусу чека: {0} → {1}"
MANUAL_CHANGE = "Статус чека змінюється лише командами"
OTHER_CASHIER_CANCEL = "Скасувати чужий чек може лише керівник"
PIN_REQUIRED = "Скасувати чек із записаними рядками можна лише з PIN керівника"


def _machine() -> dict:
    return STATUS_MACHINES[DOCTYPE]


def transition_allowed(from_status, to_status) -> bool:
    return (from_status, to_status) in _machine()["transitions"]


def commands(status) -> list:
    """Commands offered for a receipt in the status."""
    return list(_machine()["commands"].get(status, []))


def rows_editable(receipt) -> bool:
    """The rows are editable only in «Чернетка» and «Очікує оплати»."""
    return receipt.get(FIELD) in EDITABLE_STATUSES


def check_cancel_right(receipt, user=None, manager_override=False):
    """«Скасувати чек»: the cashier cancels their own receipt; another's — «Керівник»;
    a receipt with recorded rows — with the manager PIN (`manager_override`)."""
    user = user or frappe.session.user
    is_head = HEAD_ROLE in frappe.get_roles(user)
    if not is_head and receipt.get("owner") and receipt.owner != user:
        frappe.throw(_(OTHER_CASHIER_CANCEL))
    if receipt.get("inventory") and not (manager_override or is_head):
        frappe.throw(_(PIN_REQUIRED))


def check_transition(receipt, new_status, user=None, manager_override=False):
    old = receipt.get(FIELD)
    if not transition_allowed(old, new_status):
        frappe.throw(_(INVALID_TRANSITION).format(old, new_status))
    if new_status == "cancelled":
        check_cancel_right(receipt, user, manager_override)


def set_status(receipt, new, user=None, manager_override=False, save=True):
    """Move the receipt to `new` by a command: check the transition and the rights, then save."""
    check_transition(receipt, new, user, manager_override)
    receipt.receipt_status = new
    receipt.flags.receipt_status_command = True
    if save:
        receipt.save()
    return receipt


def check_manual_change(receipt):
    """The field is changed by commands only (see `set_status`)."""
    if receipt.is_new() or receipt.flags.receipt_status_command:
        return
    before = receipt.get_doc_before_save()
    if before and before.get(FIELD) != receipt.get(FIELD):
        frappe.throw(_(MANUAL_CHANGE))


def _returned_qty(receipt_name) -> dict:
    """Posted returned quantity by the receipt row."""
    rows = frappe.db.sql(
        """select ri.receipt_row, sum(ri.qty) from `tabPOS Return Item` ri
        join `tabPOS Return` r on r.name = ri.parent
        where r.receipt = %s and r.docstatus = 1 group by ri.receipt_row""",
        receipt_name,
    )
    return {row: flt(qty) for row, qty in rows}


def is_fully_returned(receipt) -> bool:
    items = receipt.get("items") or []
    if not items:
        return False
    returned = _returned_qty(receipt.name)
    return all(flt(returned.get(row.name)) >= flt(row.qty) for row in items)


def mark_returned_if_full(receipt) -> bool:
    """`fiscalized → returned` (automatic) when the whole quantity of every row is returned."""
    if receipt.get(FIELD) != "fiscalized" or not is_fully_returned(receipt):
        return False
    receipt.receipt_status = "returned"
    receipt.flags.receipt_status_command = True
    # the posted receipt is not re-saved: only the status column is updated (the return posting is ROZ-110)
    frappe.db.set_value(DOCTYPE, receipt.name, FIELD, "returned", update_modified=False)
    return True
