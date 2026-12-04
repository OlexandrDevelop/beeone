# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Control of negative balances of the register «POS Cash Register» (ROZ-005)."""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core import balances as core_balances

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


CASH_BOX_SHORT = "У касі „{0}“ недостатньо готівки"


def _expenses(rows, dimensions, resource):
    """{key: expense} of the rows for the register (only keys with a net expense)."""
    net = {}
    for row in rows or []:
        key = tuple((row.get(d) or None) for d in dimensions)
        net[key] = net.get(key, 0.0) + flt(row.get(resource))
    return {key: flt(-value, 2) for key, value in net.items() if flt(-value, 2) > 0}


def _balance(register, dimensions, key, resource):
    filters = {d: v for d, v in zip(dimensions, key, strict=True) if v}
    rows = core_balances.current_balance(register, filters=filters, lock=True, resources=[resource])
    return flt(sum(flt(r.get(resource)) for r in rows), 2)


def check_before_device(pos_cash_rows=None, cash_rows=None, message=None):
    """The cash of the operation is checked before any command of the fiscal device (T-2614).

    `pos_cash_rows` / `cash_rows` are the rows the document will write into «Гроші в касах РРО» / «Гроші»; nothing is
    written yet, so the balance after the document is the current balance minus its expense. The rights are the ones
    of the posting: a negative POS register only for «Адміністратор» (`allow`), a negative cash box only with the
    right of the money (`money.balances.allow`). The check of the posting itself stays (the journal of an override
    is written there).
    """
    from beeone_app.money import balances as money_balances

    for key, expense in _expenses(pos_cash_rows, KEY_DIMENSIONS, "amount").items():
        before = _balance(REGISTER, KEY_DIMENSIONS, key, "amount")
        if before - expense < 0 and not allow():
            frappe.throw(
                _(message or "У касі РРО недостатньо готівки: залишок {0}").format(f"{before:.2f}"),
                frappe.ValidationError,
            )

    dimensions = money_balances.KEY_DIMENSIONS
    for key, expense in _expenses(cash_rows, dimensions, money_balances.RESOURCE).items():
        before = _balance(money_balances.REGISTER, dimensions, key, money_balances.RESOURCE)
        if before - expense < 0 and not money_balances.allow():
            account = key[dimensions.index("cash_account")]
            title = frappe.db.get_value("Cash Box", account, frappe.get_meta("Cash Box").title_field or "name")
            frappe.throw(_(CASH_BOX_SHORT).format(title or account), frappe.ValidationError)
