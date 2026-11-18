# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Stock Count document, «Інвентаризація запасів» (SKL-020): structure, numbering, rights.

Header and row behavior and the checks (stock_count_form.py) are SKL-021…SKL-023; posting is SKL-024.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ІНВ"


class StockCount(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_validate(self):
        # the server recalculates the deviations of the rows (А20); the totals are recalculated by the form hook
        from hivefirm.inventory.doctype.stock_count.stock_count_form import recalc_row

        for row in self.get("inventory") or []:
            recalc_row(row)

    def validate(self):
        from hivefirm.inventory.doctype.stock_count import stock_count_form as form

        form.check_header(self)
        form.check_rows(self)

    def before_submit(self):
        from hivefirm.inventory.doctype.stock_count import stock_count_form as form

        form.check_on_post(self)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user
