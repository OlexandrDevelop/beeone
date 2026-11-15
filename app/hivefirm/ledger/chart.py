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


LEDGER_ENTRY = "Ledger Entry"

# (fieldname, restrict_rows) of the dimensions. The subconto values (Data 140) join the dimensions with
# Ledger Totals (BUH-050): without a totals DocType the platform key limit (3072 bytes) forbids six of them.
_ENTRY_DIMENSIONS = [
    ("organization", 1), ("account_dr", 0), ("currency_dr", 0), ("account_cr", 0), ("currency_cr", 0),
]
_ENTRY_RESOURCES = ["amount", "qty_dr", "qty_cr", "currency_amount_dr", "currency_amount_cr"]

# composite indexes (tag -> columns) of the entries; (registrar_type, registrar) comes from the platform
ENTRY_INDEXES = {
    "org_date": ["organization", "posting_date"],
    "dr_date": ["account_dr", "posting_date"],
    "cr_date": ["account_cr", "posting_date"],
}


def ensure_chart_of_accounts():
    """Create or update the chart mapping for Ledger Account and the Ledger Entry register."""
    existing = frappe.db.get_value("Chart of Accounts", {"account_doctype": "Ledger Account"}, "name")
    if existing:
        doc = frappe.get_doc("Chart of Accounts", existing)
        for field, value in CHART_FIELDS.items():
            doc.set(field, value)
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc({"doctype": "Chart of Accounts", **CHART_FIELDS})
        doc.insert(ignore_permissions=True)
    ensure_ledger_entry_register()
    return doc


def ensure_ledger_entry_register():
    """Create or update the Accounting register record of Ledger Entry and its indexes."""
    if not frappe.db.exists("DocType", LEDGER_ENTRY):
        return None
    values = {
        "register_kind": "Accounting",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        "totals": "Monthly turnovers",
    }
    fields = [
        {"doctype": "Register Field", "fieldname": name, "role": "Dimension", "restrict_rows": restrict}
        for name, restrict in _ENTRY_DIMENSIONS
    ] + [{"doctype": "Register Field", "fieldname": name, "role": "Resource"} for name in _ENTRY_RESOURCES]
    if frappe.db.exists("Register", LEDGER_ENTRY):
        reg = frappe.get_doc("Register", LEDGER_ENTRY)
        reg.update(values)
        reg.set("fields", fields)
        reg.save(ignore_permissions=True)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": LEDGER_ENTRY, **values, "fields": fields})
        reg.insert(ignore_permissions=True)
    from frappe.beeone import db

    table = "tab" + LEDGER_ENTRY
    if db.table_exists(table):
        for tag, columns in ENTRY_INDEXES.items():
            db.ensure_index(table, tag, columns)
    return reg


def has_entries(account):
    """True when a Ledger Entry posts to the account on either side (Dr or Cr)."""
    if not frappe.db.table_exists(LEDGER_ENTRY):
        return False
    return bool(
        frappe.db.exists(LEDGER_ENTRY, {"account_dr": account})
        or frappe.db.exists(LEDGER_ENTRY, {"account_cr": account})
    )


after_install = ensure_chart_of_accounts
after_migrate = ensure_chart_of_accounts


def has_entries(account) -> bool:
    """True if a Ledger Entry exists with the account in debit or credit.

    The Ledger Entry register (BUH-004) does not exist yet, so there are no entries.
    """
    if not frappe.db.exists("DocType", "Ledger Entry"):
        return False
    return bool(
        frappe.db.exists("Ledger Entry", {"debit_account": account})
        or frappe.db.exists("Ledger Entry", {"credit_account": account})
    )
