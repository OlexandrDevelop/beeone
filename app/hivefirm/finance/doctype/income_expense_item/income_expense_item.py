# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Income Expense Item hierarchical catalog (FIN-016)."""

import frappe

from hivefirm.core.catalog import HiveFirmCatalog


class IncomeExpenseItem(HiveFirmCatalog):
    """Income and expense items: one tree catalog with an income/expense kind."""

    nsm_parent_field = "parent_item"

    def autoname(self):
        if not self.code:
            self.assign_code()
        self.name = self.code

    def before_insert(self):
        if not self.code:
            self.assign_code()

    def assign_code(self):
        codes = frappe.get_all(
            "Income Expense Item",
            filters={"code": ["is", "set"]},
            pluck="code",
            order_by="code desc",
            limit_page_length=50,
        )
        number = max([int(c) for c in codes if str(c).isdigit()] or [0]) + 1
        self.code = f"{number:09d}"
