# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «бухоблік» (ledger)."""

import string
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
