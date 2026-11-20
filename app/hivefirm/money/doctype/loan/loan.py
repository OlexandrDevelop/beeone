# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Loan catalog (docs/гроші/кредити-і-позики.md, GRO-330)."""

import frappe

from hivefirm.core.catalog import HiveFirmCatalog


class Loan(HiveFirmCatalog):
    """Received bank credits, loans and repayable financial aid: the terms of one loan contract."""

    def autoname(self):
        # Nine-digit codes sort lexically like numbers.
        existing = frappe.get_all(
            "Loan",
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
        # The organization and the currency are not chosen by hand: they are those of the contract.
        if self.contract:
            organization, currency = frappe.db.get_value(
                "Counterparty Contract", self.contract, ["organization", "settlement_currency"]
            ) or (None, None)
            self.organization = organization
            self.currency = currency
