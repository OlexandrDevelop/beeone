# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2872 (audit T-2858, 2.13): the item «Собівартість реалізованих необоротних активів» leads to 943, not 972.

Since T-2813 the account 972 is «Втрати від зменшення корисності активів»; by the Instruction № 291 the cost of the
sold non-current assets is 943 (line 2180 of Ф2, not 2270). Source of truth: docs/бухоблік/рахунки-обліку.md.

The «Рахунки обліку» row of the item (purpose «income_expense», no organization and no warehouse) is corrected only
while it still holds the old default 972; any other account, and a row of an organization or a warehouse, is the
user's own and stays. Ledger entries are not touched (see the comment of the task for the re-posting).
A repeated run changes nothing.
"""

import frappe

OLD_ACCOUNT = "972"
NEW_ACCOUNT = "943"


def execute():
    if not frappe.db.exists("DocType", "Ledger Account Mapping") or not frappe.db.exists("Ledger Account", NEW_ACCOUNT):
        return
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": "cost_of_assets_sold"}, "name")
    if not item:
        return
    rows = frappe.get_all(
        "Ledger Account Mapping",
        filters={
            "account_purpose": "income_expense",
            "organization": ["is", "not set"],
            "warehouse": ["is", "not set"],
            "object_type": "Income Expense Item",
            "object": item,
            "account": OLD_ACCOUNT,
        },
        pluck="name",
    )
    for name in rows:
        frappe.db.set_value("Ledger Account Mapping", name, "account", NEW_ACCOUNT, update_modified=False)
