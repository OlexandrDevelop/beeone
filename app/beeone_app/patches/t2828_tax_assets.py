# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2828: the tax accounting of the property on existing sites (docs/майно/необоротні-активи.md › А4).

Additive and idempotent, the data stay:
- the new column `tax_group` of the Fixed Asset and the new register «Asset Group Norm» are created by the reload;
- the missing accounts 102, 107, 108, 111, 113–117 are created (the installer skips an existing code); the account 117
  is named «Інші необоротні матеріальні активи» by the Instruction № 291 — only while it still has the old wrong name
  «Тимчасові (нетитульні) споруди» (the temporary structures are 113); its entries keep the account;
- the empty `tax_group` of the fixed assets gets the default group of ПКУ ст. 138.3.3 of the accounting group; a value
  entered by a user is kept (an intangible has none);
- the register gets the initial norms only for a group without any record.
A repeated run changes nothing.
"""

import frappe

OLD_117 = "Тимчасові (нетитульні) споруди"
NEW_117 = "Інші необоротні матеріальні активи"


def execute():
    if not frappe.db.exists("DocType", "Fixed Asset"):
        return
    frappe.reload_doc("assets", "doctype", "asset_group_norm")
    frappe.reload_doc("assets", "doctype", "fixed_asset")
    accounts()
    backfill_tax_group()
    from beeone_app.assets import norms

    norms.ensure_defaults()


def accounts():
    if not frappe.db.exists("DocType", "Ledger Account") or not frappe.db.exists("Ledger Account", "10"):
        return
    from beeone_app.ledger.install import install_accounts_class12

    install_accounts_class12()
    if frappe.db.get_value("Ledger Account", "117", "account_name") == OLD_117:
        frappe.db.set_value(
            "Ledger Account",
            "117",
            {
                "account_name": NEW_117,
                "display_title": f"117 {NEW_117}",
                "description": "Облік інших необоротних матеріальних активів",
            },
            update_modified=False,
        )


def backfill_tax_group():
    from beeone_app.assets import enums

    for group, allowed in enums.ASSET_GROUP_TAX_GROUPS.items():
        frappe.db.sql(
            'UPDATE "tabFixed Asset" SET tax_group = %s WHERE asset_group = %s AND (tax_group IS NULL OR tax_group = \'\')',
            (allowed[0], group),
        )
