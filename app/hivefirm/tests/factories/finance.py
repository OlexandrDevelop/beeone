# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the finance module."""

try:
    from hivefirm.tests.factories import make_tag
except (ImportError, ModuleNotFoundError):
    import random
    import string

    def make_tag(n=6, alphabet=string.ascii_lowercase + string.digits):
        return "".join(random.choice(alphabet) for _ in range(n))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_business_line(**values):
    """Create a Business Line document with a unique default title."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Business Line",
        "title": f"Business Line {tag}",
        "is_overhead": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.finance.doctype.business_line.business_line import BusinessLine

    return BusinessLine(defaults)


def make_income_expense_item(**values):
    """Create an Income Expense Item (default: direct expense on account 70)."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Income Expense Item",
        "title": f"Income Expense Item {tag}",
        "is_group": 0,
        "item_kind": "expense",
        "expense_class": "direct",
        "expense_element": "Інші операційні витрати",
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        if not defaults.get("management_account") and hasattr(frappe, "db") and frappe.db:
            account = frappe.db.get_value("Management Account", {"code": "70"}, "name")
            if not account:
                account = make_management_account(
                    code="70", title="Витрати", account_type="active"
                ).name
            defaults["management_account"] = account
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.finance.doctype.income_expense_item.income_expense_item import IncomeExpenseItem

    return IncomeExpenseItem(defaults)


def make_management_account(**values):
    """Create a Management Account document with unique default code and title."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Management Account",
        "code": f"M{tag[:5]}",
        "title": f"Management Account {tag}",
        "account_type": "active",
        "is_group": 0,
        "off_balance": 0,
        "currency_accounting": 0,
        "quantity_accounting": 0,
        "deletion_mark": 0,
        "subconto": [],
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.finance.doctype.management_account.management_account import ManagementAccount

    return ManagementAccount(defaults)


def make_month_closing(**values):
    """Create a draft Month Closing for a fresh organization (first day of a month)."""
    defaults = {"doctype": "Month Closing", "period_month": "2026-01-01"}
    defaults.update(values)

    if not defaults.get("organization"):
        from hivefirm.tests.factories.company import make_organization

        defaults["organization"] = make_organization().name

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.finance.doctype.month_closing.month_closing import MonthClosing

    return MonthClosing(defaults)


def make_period_lock(**values):
    """Create a Period Lock for a fresh organization (idempotent on a shared stack)."""
    defaults = {"doctype": "Period Lock", "organization_type": "Organization", "lock_date": "2026-01-31"}
    defaults.update(values)

    if not defaults.get("organization"):
        from hivefirm.tests.factories.company import make_organization

        defaults["organization"] = make_organization().name

    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
