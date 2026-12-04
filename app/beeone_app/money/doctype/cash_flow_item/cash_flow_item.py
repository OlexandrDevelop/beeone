# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Cash Flow Item catalog."""

import frappe

from beeone_app.core.catalog import HiveFirmCatalog


class CashFlowItem(HiveFirmCatalog):
    """Hierarchical catalog of cash-flow items."""

    def validate(self):
        super().validate()
        from beeone_app.money.doctype.cash_flow_item.cash_flow_item_form import validate_item

        validate_item(self)

    def on_trash(self):
        from beeone_app.money.doctype.cash_flow_item.cash_flow_item_form import check_trash

        check_trash(self)

    def autoname(self):
        # Codes are always nine digits, so lexical descending order is also
        # numeric descending order and remains portable across DB engines.
        existing = frappe.get_all(
            "Cash Flow Item",
            filters={"code": ["is", "set"]},
            fields=["code"],
            order_by="code desc",
            limit_page_length=1,
        )
        last_code = existing[0].get("code") if existing else None
        next_code = int(last_code or 0) + 1
        self.code = f"{next_code:09d}"
        self.name = self.code

