# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch to create predefined Income Expense Item records (FIN-530)."""

import frappe
from beeone_app.finance.data.income_expense_items import (
    EXPENSE_ACCOUNT,
    INCOME_ACCOUNT,
    PREDEFINED,
)


def _account(code, title):
    """Return the name of the Management Account with the code, creating it if absent."""
    name = frappe.db.get_value("Management Account", {"code": code})
    if name:
        if frappe.db.get_value("Management Account", name, "account_type") != "result":
            frappe.db.set_value("Management Account", name, "account_type", "result")
        return name
    doc = frappe.get_doc({
        "doctype": "Management Account",
        "code": code,
        "title": title,
        "account_type": "result",
    })
    doc.flags.ignore_permissions = True
    doc.insert()
    return doc.name


def ensure_predefined_items():
    """Create missing predefined items; existing ones (even renamed) are left as they are."""
    if not frappe.db.table_exists("Income Expense Item") or not frappe.db.table_exists(
        "Management Account"
    ):
        return

    for code in (INCOME_ACCOUNT, EXPENSE_ACCOUNT):  # existing databases: fix the account type even when no item is missing
        _account(code, "Доходи" if code == INCOME_ACCOUNT else "Витрати")

    accounts = {}
    for predefined_id, title, kind, expense_class, element in PREDEFINED:
        if frappe.db.exists("Income Expense Item", {"predefined_id": predefined_id}):
            continue

        if kind not in accounts:
            if kind == "income":
                accounts[kind] = _account(INCOME_ACCOUNT, "Доходи")
            else:
                accounts[kind] = _account(EXPENSE_ACCOUNT, "Витрати")

        doc = frappe.get_doc({
            "doctype": "Income Expense Item",
            "title": title,
            "is_group": 0,
            "item_kind": kind,
            "expense_class": expense_class or "",
            "distribution_method": "by_revenue" if expense_class == "indirect" else "",
            "management_account": accounts[kind],
            "expense_element": element or "",
            "predefined_id": predefined_id,
        })
        doc.flags.ignore_permissions = True
        doc.insert()


def execute():
    # the helper is also called at runtime (install, setup, tests) and leaves the commit to its caller
    ensure_predefined_items()
    frappe.db.commit()
