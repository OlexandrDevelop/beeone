# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Income Expense Items of the new accounting areas for existing sites (T-2284, FIN-540).
Source of truth: docs/фінанси/статті-доходів-і-витрат.md.

Creates the missing items "Оренда", "Спецодяг і МШП", "Давальницька переробка", "Гарантійні зобов'язання",
"Дооцінка необоротних активів" and "Інші операційні доходи". An item is looked up by `predefined_id`, so one the user
renamed or changed is never overwritten or duplicated; an income item titled "Інші операційні доходи" that already
exists without `predefined_id` is adopted instead of creating a second one. A repeated run changes nothing.
"""

import frappe

from beeone_app.finance.data.income_expense_items import PREDEFINED_T2284
from beeone_app.finance.patches.create_predefined_items import execute as create_predefined_items


def _adopt_existing_other_operating_income():
    """Mark a user-made root item «Інші операційні доходи» (income) as the predefined one."""
    if frappe.db.exists("Income Expense Item", {"predefined_id": "other_operating_income"}):
        return
    name = frappe.db.get_value(
        "Income Expense Item",
        {"title": "Інші операційні доходи", "item_kind": "income", "is_group": 0, "predefined_id": ["in", ["", None]]},
    )
    if name:
        frappe.db.set_value("Income Expense Item", name, "predefined_id", "other_operating_income",
                            update_modified=False)


def execute():
    if not frappe.db.table_exists("Income Expense Item"):
        return
    _adopt_existing_other_operating_income()
    create_predefined_items()  # creates only the predefined ids that are missing
