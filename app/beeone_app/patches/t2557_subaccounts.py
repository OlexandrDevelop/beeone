# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2557: the subaccounts of the second order as in 1C (1121, 3721, 6411…6416, 6431…6435, 6441…6443, 6851…, 731…733);
the entries of HiveFirm on their parents move to the subaccounts. The entries of 1C go to the subaccounts of 1C by
`beeone_app.migration.utp.ledger_import.split_subaccounts` (it needs the 1C dump)."""

import frappe


def execute():
    if not frappe.db.exists("DocType", "Ledger Account") or not frappe.db.exists("Ledger Account", "641"):
        return
    from beeone_app.ledger.install import install_subaccounts
    from beeone_app.ledger.subaccounts import move_entries

    install_subaccounts()
    move_entries(dry=False)
