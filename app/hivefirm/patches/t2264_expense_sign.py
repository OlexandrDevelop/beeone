# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration to the single sign rule of the registers (T-2264).
Source of truth: docs/05-платформа.md («Знак видатку»).

An expense is stored with the minus sign (the movement field keeps `expense`), so the balance of a register is the
plain sum of its resources, as `frappe.beeone.registers.query.balance` computes it. The money registers below used to
store the expense as a positive number; their rows are turned over here and the totals tables are rebuilt. The other
registers (stock, settlements, orders, VAT, ...) were already written with the sign.

Idempotent: only a positive resource of an expense row is turned over (a row that already carries the sign is left
as it is), and the patch leaves a marker, so a repeated run changes nothing even after the new code wrote an expense.
"""

import frappe

MARKER = "hivefirm_expense_sign_rule"

# register -> (movement field, resources that carried the expense as a positive number)
REGISTERS = {
    "Cash Balance": ("direction", ("amount_currency", "amount")),
    "Payment Calendar": ("movement", ("amount_currency", "amount")),
    "Payroll Settlements": ("direction", ("amount",)),
    "Acquiring Settlements": ("direction", ("amount_currency", "amount")),
    "Invoices for Payment Register": ("direction", ("amount",)),
}


def turn_over(doctype, movement_field, resources) -> int:
    """Turn the positive resources of the expense rows of `doctype` to negative; returns the number of rows changed."""
    table = f"tab{doctype}"
    if not frappe.db.table_exists(doctype):
        return 0
    columns = set(frappe.db.get_table_columns(doctype))
    resources = [r for r in resources if r in columns]
    if movement_field not in columns or not resources:
        return 0
    positive = " OR ".join(f'"{r}" > 0' for r in resources)
    where = f'"{movement_field}" = %s AND ({positive})'
    count = frappe.db.sql(f'SELECT COUNT(*) FROM "{table}" WHERE {where}', ("expense",))[0][0]  # noqa: S608
    if count:
        assignments = ", ".join(f'"{r}" = CASE WHEN "{r}" > 0 THEN -"{r}" ELSE "{r}" END' for r in resources)
        frappe.db.sql(f'UPDATE "{table}" SET {assignments} WHERE {where}', ("expense",))  # noqa: S608
    return count


def rebuild(doctype):
    from frappe.beeone.registers import totals

    if frappe.db.exists("Register", doctype):
        totals.rebuild_totals(frappe.get_doc("Register", doctype))


def execute():
    if frappe.defaults.get_global_default(MARKER):
        return
    for doctype, (movement_field, resources) in REGISTERS.items():
        if turn_over(doctype, movement_field, resources):
            rebuild(doctype)
    frappe.defaults.set_global_default(MARKER, "1")
    frappe.db.commit()
