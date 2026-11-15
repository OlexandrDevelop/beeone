# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger install hooks: predefined subconto kinds and chart of accounts."""

import frappe

from hivefirm.ledger.chart import ensure_chart_of_accounts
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
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)


def setup_ledger():
    install_subconto_kinds()
    ensure_chart_of_accounts()


after_install = setup_ledger
after_migrate = setup_ledger
