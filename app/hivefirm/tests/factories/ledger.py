# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «бухоблік» (ledger)."""

import string
import secrets
from hivefirm.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_subconto_kind(**values):
    """Фабрика для створення запису Subconto Kind з унікальним кодом та назвою."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Subconto Kind",
        "name": f"kind_{tag}",
        "kind_name": f"Subconto {tag}",
        "is_dynamic": 0,
        "reference_doctype": "DocType",
        "allowed_doctypes": None,
        "is_predefined": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if defaults.get("is_dynamic"):
        if "allowed_doctypes" not in values or not defaults.get("allowed_doctypes"):
            defaults["allowed_doctypes"] = "DocType"
        if "reference_doctype" not in values:
            defaults["reference_doctype"] = None

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.ledger.doctype.subconto_kind.subconto_kind import SubcontoKind
    doc = SubcontoKind(defaults)
    return doc


def make_ledger_account(code=None, **values):
    """Create a Ledger Account with optional Subconto Kind names."""
    if frappe is None:
        raise RuntimeError("Frappe is required to create a Ledger Account")

    subconto = values.pop("subconto", [])
    if code is None:
        while True:
            code = str(secrets.randbelow(900000000) + 100000000)
            if not frappe.db.exists("Ledger Account", code):
                break

    rows = []
    for kind in subconto:
        if not frappe.db.exists("Subconto Kind", kind):
            make_subconto_kind(name=kind, kind_name=kind)
        rows.append({"subconto_kind": kind, "turnover_only": 0})

    doc = frappe.get_doc({
        "doctype": "Ledger Account",
        "code": code,
        "account_name": f"Test account {code}",
        "account_kind": "active_passive",
        **values,
    })
    doc.set("subconto", rows)
    doc.insert(ignore_permissions=True)
    return doc
