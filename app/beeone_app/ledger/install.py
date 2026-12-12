# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ledger install: predefined subconto kinds (called from core install/migrate hooks)."""

import frappe

from beeone_app.ledger.data.required_subconto import EXEMPT, is_required
from beeone_app.ledger.data.subconto_kinds import PREDEFINED_SUBCONTO_KINDS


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


def _row(code, kind, turnover_only) -> dict:
    """A row of the table «Субконто» of the account `code`; a required kind is flagged (T-2832)."""
    return {"subconto_kind": kind, "turnover_only": turnover_only, "is_required": is_required(code, kind)}


def mark_required_subconto() -> int:
    """Flag the required subconto of the existing accounts (the patch t2832); only flags a row, except the exempt accounts
    of `required_subconto.EXEMPT`, which are cleared (the first version of the patch flagged them). Returns rows changed."""
    changed = 0
    for row in frappe.get_all(
        "Ledger Account Subconto", filters={"parenttype": "Ledger Account", "parent": ["in", list(EXEMPT)], "is_required": 1},
        pluck="name",
    ):
        frappe.db.set_value("Ledger Account Subconto", row, "is_required", 0, update_modified=False)
        changed += 1
    rows = frappe.get_all(
        "Ledger Account Subconto", filters={"parenttype": "Ledger Account", "is_required": 0},
        fields=["name", "parent", "subconto_kind"],
    )
    for row in rows:
        if is_required(row.parent, row.subconto_kind):
            frappe.db.set_value("Ledger Account Subconto", row.name, "is_required", 1, update_modified=False)
            changed += 1
    return changed


def install_accounts_class0():
    """Create missing predefined accounts 000 and class 0; never touch existing ones."""
    from beeone_app.ledger.data.accounts_class0 import ACCOUNTS_CLASS0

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
                "subconto": [_row(code, k, t) for k, t in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class12():
    """Create missing predefined accounts of classes 1-2; never touch existing ones."""
    from beeone_app.ledger.data.accounts_class12 import ACCOUNTS_CLASS12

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
                "subconto": [_row(code, s, 0) for s in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class34():
    """Create missing predefined accounts of classes 3-4; never touch existing ones."""
    from beeone_app.ledger.data.accounts_class34 import ACCOUNTS_CLASS34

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
                "subconto": [_row(code, k, t) for k, t in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class7():
    """Create missing predefined accounts of class 7 and account 79; never touch existing ones."""
    from beeone_app.ledger.data.accounts_class7 import ACCOUNTS_CLASS7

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
                "subconto": [_row(code, k, t) for k, t in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def install_accounts_class9():
    """Create missing predefined accounts of class 9 (and 98); never touch existing ones."""
    from beeone_app.ledger.data.accounts_class9 import ACCOUNTS_CLASS9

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
                "subconto": [_row(code, k, t) for k, t in subconto],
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
    from beeone_app.ledger.data.accounts_class56 import ACCOUNTS_CLASS56

    codes = [row[0] for row in ACCOUNTS_CLASS56]
    for code, account_name, kind, flags, subconto in ACCOUNTS_CLASS56:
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
                "currency_accounting": 1 if "В" in flags else 0,
                "quantity_accounting": 0,
                "off_balance": 0,
                "is_predefined": 1,
                "description": account_name,
                "subconto": [_row(code, s, 0) for s in subconto],
            }
        )
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)
    install_subaccounts()


def install_subaccounts():
    """Create the subaccounts of the second order as in 1C (T-2557); the parent account becomes a group.

    A subaccount takes the subconto and the quantity accounting of its parent, except the quantity subaccounts 1122/1322
    (item and warehouse, T-2813). The entries the parent already has are
    moved by `beeone_app.ledger.subaccounts.move_entries` (the patch t2557); new entries go to the subaccounts.
    """
    from beeone_app.ledger.data.accounts_subaccounts import QUANTITY_SUBACCOUNTS, SUBACCOUNTS, parent_of

    for code, account_name, kind, currency in SUBACCOUNTS:
        parent = parent_of(code)
        if frappe.db.exists("Ledger Account", code) or not frappe.db.exists("Ledger Account", parent):
            continue
        source = frappe.get_doc("Ledger Account", parent)
        quantity = source.quantity_accounting
        subconto = [_row(code, r.subconto_kind, r.turnover_only) for r in source.subconto]
        if code in QUANTITY_SUBACCOUNTS:
            quantity = 1
            subconto = [_row(code, k, 0) for k in QUANTITY_SUBACCOUNTS[code]]
        doc = frappe.get_doc(
            {
                "doctype": "Ledger Account",
                "code": code,
                "account_name": account_name,
                "account_kind": kind,
                "parent_account": parent,
                "currency_accounting": currency,
                "quantity_accounting": quantity,
                "off_balance": source.off_balance,
                "is_predefined": 1,
                "description": account_name,
                "subconto": subconto,
            }
        )
        doc.flags.ignore_links = True
        doc.flags.split_parent = True
        doc.insert(ignore_permissions=True)
    install_tax_subaccounts()


def install_tax_subaccounts():
    """The account of a predefined tax kind on 641 is its subaccount (ПДФО 6411, ПДВ 6412, …)."""
    from beeone_app.ledger.data.accounts_subaccounts import TAX_SUBACCOUNTS

    for code, account in TAX_SUBACCOUNTS.items():
        if frappe.db.exists("Tax Kind", code) and frappe.db.exists("Ledger Account", account):
            if frappe.db.get_value("Tax Kind", code, "account") == "641":
                frappe.db.set_value("Tax Kind", code, "account", account, update_modified=False)


def install_tax_kinds():
    """Create missing predefined Tax Kinds; never touch existing ones (user edits stay)."""
    from beeone_app.ledger.data.tax_kinds import PREDEFINED_TAX_KINDS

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
    install_tax_subaccounts()


def install_default_mappings():
    """Write the «Рахунки обліку» rows of predefined income/expense items; idempotent, never touches existing rows."""
    from beeone_app.ledger.data.default_accounts import DEFAULT_EXPENSE_MAPPINGS, DEFAULT_INCOME_MAPPINGS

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
