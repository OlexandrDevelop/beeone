# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Acquiring Terminal catalog."""

import frappe

from beeone_app.core.catalog import HiveFirmCatalog


class AcquiringTerminal(HiveFirmCatalog):
    """Catalog of acquiring contracts (terminals)."""

    def autoname(self):
        # Nine-digit codes sort lexically like numbers.
        existing = frappe.get_all(
            "Acquiring Terminal",
            filters={"code": ["is", "set"]},
            fields=["code"],
            order_by="code desc",
            limit_page_length=1,
        )
        last_code = existing[0].get("code") if existing else None
        self.code = f"{int(last_code or 0) + 1:09d}"
        self.name = self.code

    def validate(self):
        super().validate()
        # The currency is not chosen by hand: it is the currency of the settlement bank account.
        if self.bank_account:
            self.currency = frappe.db.get_value("Bank Account", self.bank_account, "currency")

    def on_trash(self):
        from beeone_app.money.doctype.acquiring_terminal.acquiring_terminal_form import check_deletable

        check_deletable(self)
