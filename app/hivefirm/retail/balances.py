# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Control of negative balances of the register «POS Cash Register» (ROZ-005)."""

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.core import balances as core_balances

REGISTER = "POS Cash Register"
KEY_DIMENSIONS = ("organization", "pos_register", "currency")
ADMIN_ROLE = "Адміністратор"


def allow():
    """Posting with a negative cash balance is allowed only to a user with the role «Адміністратор».

    The built-in user "Administrator" holds every role, but it has no exception: the role must be given to a person.
    """
    return frappe.session.user != "Administrator" and ADMIN_ROLE in frappe.get_roles()


def _log_override(pos_register):
    frappe.get_doc(
        {
            "doctype": "Activity Log",
            "subject": f"Проведення з від'ємним залишком каси РРО {pos_register}",
            "status": "Success",
            "user": frappe.session.user,
        }
    ).insert(ignore_permissions=True)


def check_pos_cash(doc, rows, message=None):
    """Check the keys of the register changed by `doc`; `rows` are the rows of the document for the register.

    The balance is taken without the shift. The register is already written when the check runs, so the balance
    before the document is the balance after it plus the expense of the document.
    """
    unposting = doc.docstatus == 2
    expenses = {}
    for row in rows or []:
        key = tuple((row.get(d) or None) for d in KEY_DIMENSIONS)
        amount = flt(row.get("amount"))
        expenses.setdefault(key, 0.0)
        # when a posting is cancelled, the income rows are the ones that are taken away
        if (amount > 0) if unposting else (amount < 0):
            expenses[key] += abs(amount)

    for values, expense in expenses.items():
        key = {d: v for d, v in zip(KEY_DIMENSIONS, values, strict=True) if v}
        balance = core_balances.current_balance(REGISTER, filters=key, lock=True, resources=["amount"])
        after = sum(flt(r.get("amount")) for r in balance)
        if after >= 0:
            continue
        if allow():
            _log_override(key.get("pos_register"))
            continue
        frappe.throw(
            _(message or "У касі РРО недостатньо готівки: залишок {0}").format(f"{flt(after + expense, 2):.2f}"),
            frappe.ValidationError,
        )
