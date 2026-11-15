# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger install: predefined subconto kinds (called from core install/migrate hooks)."""

import frappe

from hivefirm.ledger.data.subconto_kinds import PREDEFINED_SUBCONTO_KINDS


def install_subconto_kinds():
    """Create missing predefined subconto kinds; never touch existing records."""
    for code, kind_name, reference_doctype, is_dynamic, allowed in PREDEFINED_SUBCONTO_KINDS:
        if frappe.db.exists("Subconto Kind", code):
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

