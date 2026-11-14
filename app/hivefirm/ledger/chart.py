# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Chart of Accounts setup for the Ledger Account catalog."""

import frappe


CHART_FIELDS = {
    "account_doctype": "Ledger Account",
    "code_field": "code",
    "parent_account_field": "parent_account",
    "group_field": "is_group",
    "off_balance_field": "off_balance",
    "quantity_accounting_field": "quantity_accounting",
    "currency_accounting_field": "currency_accounting",
    "subconto_table_field": "subconto",
    "subconto_type_field": "subconto_kind",
    "subconto_type_doctype": "Subconto Kind",
    "subconto_reference_doctype_field": "reference_doctype",
    "subconto_is_dynamic_field": "is_dynamic",
    "subconto_turnover_only_field": "turnover_only",
}


def ensure_chart_of_accounts():
    """Create or update the chart mapping for Ledger Account."""
    existing = frappe.db.get_value("Chart of Accounts", {"account_doctype": "Ledger Account"}, "name")
    if existing:
        doc = frappe.get_doc("Chart of Accounts", existing)
        for field, value in CHART_FIELDS.items():
            doc.set(field, value)
        doc.save(ignore_permissions=True)
        return doc
    doc = frappe.get_doc({"doctype": "Chart of Accounts", **CHART_FIELDS})
    doc.insert(ignore_permissions=True)
    return doc


after_install = ensure_chart_of_accounts
after_migrate = ensure_chart_of_accounts
