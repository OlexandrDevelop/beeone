# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Management ledger (FIN-013): the Chart of Accounts of Management Account, the Accounting register of
Management Entry, its index and the column mapping of Management Totals."""

import frappe

ENTRY = "Management Entry"
ACCOUNT = "Management Account"

CHART_FIELDS = {
    "account_doctype": ACCOUNT,
    "code_field": "code",
    "parent_account_field": "parent_account",
    "group_field": "is_group",
    "off_balance_field": "off_balance",
    "quantity_accounting_field": "quantity_accounting",
    "currency_accounting_field": "currency_accounting",
    "subconto_table_field": "subconto",
    "subconto_type_field": "reference_doctype",
    "subconto_reference_doctype_field": "reference_doctype",
    "subconto_is_dynamic_field": "is_dynamic",
    "subconto_turnover_only_field": "turnover_only",
}

_DIMENSIONS = [("organization", 1), ("debit_account", 0), ("credit_account", 0)]
_RESOURCES = ["amount", "quantity_debit", "quantity_credit", "currency_amount_debit", "currency_amount_credit"]
INDEX_COLUMNS = ["organization", "posting_date", "debit_account", "credit_account"]


def accounting_totals_mapping() -> dict:
    """Mapping of the entry columns to the columns of «Management Totals» (hook beeone_accounting_totals)."""
    return {
        "chart": ACCOUNT,
        "organization": "organization",
        "amount": "amount",
        "account": {"debit": "debit_account", "credit": "credit_account"},
        "subconto": {
            "debit": ["subconto_debit_1", "subconto_debit_2", "subconto_debit_3"],
            "credit": ["subconto_credit_1", "subconto_credit_2", "subconto_credit_3"],
        },
        "quantity": {"debit": "quantity_debit", "credit": "quantity_credit"},
        "currency": {"debit": "currency", "credit": "currency"},
        "currency_amount": {"debit": "currency_amount_debit", "credit": "currency_amount_credit"},
        "totals": {
            "period": "period",
            "organization": "organization",
            "account": "account",
            "subconto": ["subconto_1", "subconto_2", "subconto_3"],
            "currency": "currency",
            "debit": "debit",
            "credit": "credit",
            "quantity": {"debit": "qty_debit", "credit": "qty_credit"},
            "currency_amount": {"debit": "currency_debit", "credit": "currency_credit"},
        },
    }


def ensure_management_ledger():
    """Idempotent: the chart record of Management Account, then the register of Management Entry."""
    if not frappe.db.exists("DocType", ACCOUNT) or not frappe.db.exists("DocType", "Chart of Accounts"):
        return
    existing = frappe.db.get_value("Chart of Accounts", {"account_doctype": ACCOUNT}, "name")
    if existing:
        chart = frappe.get_doc("Chart of Accounts", existing)
        chart.update(CHART_FIELDS)
        chart.save(ignore_permissions=True)
    else:
        frappe.get_doc({"doctype": "Chart of Accounts", **CHART_FIELDS}).insert(ignore_permissions=True)
    ensure_register()


def ensure_register():
    if not frappe.db.exists("DocType", ENTRY) or not frappe.db.exists("DocType", "Management Totals"):
        return
    values = {
        "register_kind": "Accounting",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "date_field": "posting_date",
        "totals": "Monthly turnovers",
        "totals_doctype": "Management Totals",
    }
    fields = [
        {"doctype": "Register Field", "fieldname": name, "role": "Dimension", "restrict_rows": restrict}
        for name, restrict in _DIMENSIONS
    ] + [{"doctype": "Register Field", "fieldname": name, "role": "Resource"} for name in _RESOURCES]
    if frappe.db.exists("Register", ENTRY):
        reg = frappe.get_doc("Register", ENTRY)
        reg.update(values)
        reg.set("fields", fields)
        reg.save(ignore_permissions=True)
    else:
        frappe.get_doc({"doctype": "Register", "register_doctype": ENTRY, **values, "fields": fields}).insert(
            ignore_permissions=True
        )
    from frappe.beeone import db

    if db.table_exists("tab" + ENTRY):
        db.ensure_index("tab" + ENTRY, "org_date_dr_cr", INDEX_COLUMNS)
