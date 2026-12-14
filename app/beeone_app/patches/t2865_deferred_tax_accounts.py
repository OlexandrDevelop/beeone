# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2865: the accounts 17 «Відстрочені податкові активи» and 54 «Відстрочені податкові зобов'язання» (П(С)БО 17) on
existing sites. Source of truth: docs/бухоблік/план-рахунків.md, docs/бухоблік/закриття-періоду.md («К4»).

The class installers create only the missing codes and never touch an existing account, so the patch is additive and
idempotent; the data stay.
"""

import frappe


def execute():
    if not frappe.db.exists("DocType", "Ledger Account") or not frappe.db.exists("Ledger Account", "10"):
        return
    from beeone_app.ledger.install import install_accounts_class56

    install_accounts_class56()
