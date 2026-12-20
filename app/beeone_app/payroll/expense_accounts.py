# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The expense account of the pay of a unit (T-3041).

Source of truth: docs/зарплата/нарахування-зарплати.md («Рахунок витрат за підрозділом»). Інструкція № 291: the pay of
the staff of production goes Дт 23 (виробництво), of the sales Дт 93, of the administration Дт 92, of the other operating
activity Дт 91 (Кт 661); the unit names its account, a unit without one takes the account of the nearest group above it.
"""

import frappe

PAYROLL_EXPENSE_ACCOUNTS = ("23", "91", "92", "93")


def department_account(department):
    """«Рахунок витрат на оплату праці» of the unit or of its nearest group above it, else None."""
    seen = set()
    while department and department not in seen:
        seen.add(department)
        account, parent = frappe.db.get_value("Business Unit", department, ["payroll_expense_account", "parent_business_unit"]) or (None, None)
        if account:
            return account
        department = parent
    return None
