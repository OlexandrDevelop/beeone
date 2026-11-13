# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Cash Flow Item catalog."""

import frappe

from hivefirm.core.catalog import HiveFirmCatalog


class CashFlowItem(HiveFirmCatalog):
    """Hierarchical catalog of cash-flow items."""

    def autoname(self):
        last_code = frappe.db.sql(
            """
            SELECT MAX(CAST(code AS UNSIGNED))
            FROM `tabCash Flow Item`
            WHERE code IS NOT NULL AND code != ''
            """,
            as_list=True,
        )[0][0]
        next_code = int(last_code or 0) + 1
        self.code = f"{next_code:09d}"
        self.name = self.code

