# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-022: Tax Kind header behaviour (docs/бухоблік/податки-і-збори.md)."""

import frappe
from frappe import _

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_copy, on_create

DOCTYPE = "Tax Kind"
DEFAULT_ACCOUNT = "6415"  # «Розрахунки з інших податків» (T-2557); 641 is a group
TAX_ACCOUNT_ROOTS = ("641", "642", "651")


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def tax_accounts():
    """Accounts 641, 642, 651 and their subaccounts."""
    names = frappe.get_all("Ledger Account", pluck="name")
    return sorted(n for n in names if n.startswith(TAX_ACCOUNT_ROOTS))


@on_create(DOCTYPE)
def fill_new_tax_kind(doc):
    _set(doc, "code", None)
    _set(doc, "tax_name", None)
    _set(doc, "is_predefined", 0)
    if frappe.db.exists("Ledger Account", DEFAULT_ACCOUNT):
        _set(doc, "account", DEFAULT_ACCOUNT)


@on_copy(DOCTYPE)
def copy_tax_kind(doc, source):
    _set(doc, "code", None)
    _set(doc, "tax_name", (source.get("tax_name") or "") + _(" (копія)"))
    _set(doc, "account", source.get("account"))
    _set(doc, "budget_code", source.get("budget_code"))
    _set(doc, "is_predefined", 0)


@choice(DOCTYPE, "account", message="Рахунок «{значення}» не підходить: дозволені 641, 642, 651 та їхні субрахунки")
def account_choices(doc, row=None):
    return {"name": ["in", tax_accounts() or [""]], "is_group": 0}


def read_only_fields(doc):
    """Code and account are fixed in predefined elements; the name stays editable."""
    is_predefined = doc.get("is_predefined") if hasattr(doc, "get") else getattr(doc, "is_predefined", 0)
    return ["code", "account"] if int(is_predefined or 0) else []
