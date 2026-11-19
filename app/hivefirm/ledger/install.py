# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger install: predefined subconto kinds (called from core install/migrate hooks)."""

import frappe

from hivefirm.ledger.data.subconto_kinds import PREDEFINED_SUBCONTO_KINDS


def install_subconto_kinds():
    """Create missing predefined subconto kinds; never touch existing records."""
    for code, kind_name, reference_doctype, is_dynamic, allowed in PREDEFINED_SUBCONTO_KINDS:
        if frappe.db.exists("Subconto Kind", code):
            _extend_allowed_doctypes(code, allowed)
            continue
        doc = frappe.get_doc(
            {
                "doctype": "Subconto Kind",
                "__newname": code,
                "kind_name": kind_name,
                "reference_doctype": reference_doctype,
                "is_dynamic": is_dynamic,
                "allowed_doctypes": ", ".join(allowed),
                "is_predefined": 1,
            }
        )
        # Predefined records come from the install, not from a user: the
        # "existing DocType" and choice checks apply to user input only.
        doc.flags.ignore_links = True
        doc.flags.ignore_validate = True
        doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True)



def _extend_allowed_doctypes(code, allowed):
    """Add the DocTypes the data file names but the stored predefined kind does not have yet; never remove one."""
    current = frappe.db.get_value("Subconto Kind", code, "allowed_doctypes") or ""
    have = [part.strip() for part in current.replace("\n", ",").split(",") if part.strip()]
    missing = [doctype for doctype in allowed if doctype not in have]
    if missing:
        frappe.db.set_value("Subconto Kind", code, "allowed_doctypes", ", ".join(have + missing), update_modified=False)


def install_accounts_class0():
    """Create missing predefined accounts 000 and class 0; never touch existing ones."""
    from hivefirm.ledger.data.accounts_class0 import ACCOUNTS_CLASS0

    codes = [row[0] for row in ACCOUNTS_CLASS0]
    for code, account_name, kind, flags, subconto, description in ACCOUNTS_CLASS0:
        if frappe.db.exists("Ledger Account", code):
            continue
        parent = max((p for p in codes if p != code and code.startswith(p)), key=len, default=None)
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account",
                "code": code,
                "account_name": account_name,
                "account_kind": kind,
                "parent_account": parent,
                "is_group": 1 if "Г" in flags else 0,
                "currency_accounting": 0,
                "quantity_accounting": 1 if "К" in flags else 0,
                "off_balance": 1 if "З" in flags else 0,
                "is_predefined": 1,
                "description": description,
                "subconto": [{"subconto_kind": k, "turnover_only": t} for k, t in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class12():
    """Create missing predefined accounts of classes 1-2; never touch existing ones."""
    from hivefirm.ledger.data.accounts_class12 import ACCOUNTS_CLASS12

    codes = [row[0] for row in ACCOUNTS_CLASS12]
    for code, account_name, kind, flags, subconto, description in ACCOUNTS_CLASS12:
        if frappe.db.exists("Ledger Account", code):
            continue
        parent = max((p for p in codes if p != code and code.startswith(p)), key=len, default=None)
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account",
                "code": code,
                "account_name": account_name,
                "account_kind": kind,
                "parent_account": parent,
                "is_group": 1 if any(p != code and p.startswith(code) for p in codes) else 0,
                "currency_accounting": 0,
                "quantity_accounting": 1 if "К" in flags else 0,
                "off_balance": 0,
                "is_predefined": 1,
                "description": description,
                "subconto": [{"subconto_kind": s, "turnover_only": 0} for s in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class34():
    """Create missing predefined accounts of classes 3-4; never touch existing ones."""
    from hivefirm.ledger.data.accounts_class34 import ACCOUNTS_CLASS34

    codes = [row[0] for row in ACCOUNTS_CLASS34]
    for code, account_name, kind, flags, subconto, description in ACCOUNTS_CLASS34:
        if frappe.db.exists("Ledger Account", code):
            continue
        parent = max((p for p in codes if p != code and code.startswith(p)), key=len, default=None)
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account",
                "code": code,
                "account_name": account_name,
                "account_kind": kind,
                "parent_account": parent,
                "is_group": 1 if any(p != code and p.startswith(code) for p in codes) else 0,
                "currency_accounting": 1 if "В" in flags else 0,
                "quantity_accounting": 0,
                "off_balance": 0,
                "is_predefined": 1,
                "description": description,
                "subconto": [{"subconto_kind": k, "turnover_only": t} for k, t in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class7():
    """Create missing predefined accounts of class 7 and account 79; never touch existing ones."""
    from hivefirm.ledger.data.accounts_class7 import ACCOUNTS_CLASS7

    codes = [row[0] for row in ACCOUNTS_CLASS7]
    for code, account_name, kind, flags, subconto, description in ACCOUNTS_CLASS7:
        if frappe.db.exists("Ledger Account", code):
            continue
        parent = max((p for p in codes if p != code and code.startswith(p)), key=len, default=None)
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account",
                "code": code,
                "account_name": account_name,
                "account_kind": kind,
                "parent_account": parent,
                "is_group": 1 if any(p != code and p.startswith(code) for p in codes) else 0,
                "currency_accounting": 1 if "В" in flags else 0,
                "quantity_accounting": 0,
                "off_balance": 0,
                "is_predefined": 1,
                "description": description,
                "subconto": [{"subconto_kind": k, "turnover_only": t} for k, t in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class9():
    """Create missing predefined accounts of class 9 (and 98); never touch existing ones."""
    from hivefirm.ledger.data.accounts_class9 import ACCOUNTS_CLASS9

    codes = [row[0] for row in ACCOUNTS_CLASS9]
    for code, account_name, kind, flags, subconto, description in ACCOUNTS_CLASS9:
        if frappe.db.exists("Ledger Account", code):
            continue
        parent = max((p for p in codes if p != code and code.startswith(p)), key=len, default=None)
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account",
                "code": code,
                "account_name": account_name,
                "account_kind": kind,
                "parent_account": parent,
                "is_group": 1 if any(p != code and p.startswith(code) for p in codes) else 0,
                "currency_accounting": 0,
                "quantity_accounting": 0,
                "off_balance": 0,
                "is_predefined": 1,
                "description": description,
                "subconto": [{"subconto_kind": k, "turnover_only": t} for k, t in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class56():
    """Create missing predefined accounts of classes 5-6; never touch existing ones."""
    # Class order: 000 and class 0 first (the core hooks call only this entry point).
    install_accounts_class0()
    install_accounts_class12()
    install_accounts_class34()
    install_accounts_class7()
    install_accounts_class9()
    from hivefirm.ledger.data.accounts_class56 import ACCOUNTS_CLASS56

    codes = [row[0] for row in ACCOUNTS_CLASS56]
    for code, account_name, kind, flags, subconto in ACCOUNTS_CLASS56:
        if frappe.db.exists("Ledger Account", code):
            continue
        parent = next((p for p in codes if p != code and code.startswith(p) and len(p) < len(code)), None)
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account",
                "code": code,
                "account_name": account_name,
                "account_kind": kind,
                "parent_account": parent,
                "is_group": 1 if "Г" in flags else 0,
                "currency_accounting": 1 if "В" in flags else 0,
                "quantity_accounting": 0,
                "off_balance": 0,
                "is_predefined": 1,
                "description": account_name,
                "subconto": [{"subconto_kind": s, "turnover_only": 0} for s in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_tax_kinds():
    """Create missing predefined Tax Kinds; never touch existing ones (user edits stay)."""
    from hivefirm.ledger.data.tax_kinds import PREDEFINED_TAX_KINDS

    for code, tax_name, account, budget_code in PREDEFINED_TAX_KINDS:
        if frappe.db.exists("Tax Kind", code):
            continue
        doc = frappe.get_doc(
            {
                "doctype": "Tax Kind",
                "code": code,
                "tax_name": tax_name,
                "account": account,
                "budget_code": budget_code,
                "is_predefined": 1,
            }
        )
        doc.flags.ignore_links = True
        doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True)


def install_default_mappings():
    """Write the «Рахунки обліку» rows of predefined income/expense items; idempotent, never touches existing rows."""
    from hivefirm.ledger.data.default_accounts import DEFAULT_EXPENSE_MAPPINGS, DEFAULT_INCOME_MAPPINGS

    rows = {pid: (account, None) for pid, account in DEFAULT_INCOME_MAPPINGS.items()}
    rows.update(DEFAULT_EXPENSE_MAPPINGS)
    for predefined_id, (account, element) in rows.items():
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id}, "name")
        if not item:
            continue
        key = {
            "account_purpose": "income_expense",
            "organization": ["is", "not set"],
            "object_type": "Income Expense Item",
            "object": item,
            "warehouse": ["is", "not set"],
        }
        if frappe.db.exists("Ledger Account Mapping", key):
            continue
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account Mapping",
                "account_purpose": "income_expense",
                "object_type": "Income Expense Item",
                "object": item,
                "account": account,
                "expense_element": element,
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)
