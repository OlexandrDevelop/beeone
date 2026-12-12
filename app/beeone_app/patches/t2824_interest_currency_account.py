# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2824: the account 684 «Розрахунки за нарахованими відсотками» is a currency account («Валютний»), so that the interest
on a foreign-currency loan is revalued by К2 (НП(С)БО 21).

The class installer skips an existing code, so the flag is set here on existing sites. The entries of 684 keep their rows:
only the flag changes (the hryvnia entries have no currency amount and are left alone by К2). A repeated run changes nothing.
"""

import frappe

ACCOUNT = "684"


def execute():
    if not frappe.db.exists("DocType", "Ledger Account") or not frappe.db.exists("Ledger Account", ACCOUNT):
        return
    if not frappe.db.get_value("Ledger Account", ACCOUNT, "currency_accounting"):
        frappe.db.set_value("Ledger Account", ACCOUNT, "currency_accounting", 1, update_modified=False)
