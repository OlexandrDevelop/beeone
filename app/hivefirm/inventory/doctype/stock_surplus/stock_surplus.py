# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Stock Surplus document, «Оприбуткування запасів» (SKL-028): structure, numbering, rights.

Header and row behavior (SKL-029, SKL-030), the checks (SKL-031) and posting (SKL-032).
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ОП"


class StockSurplus(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_submit(self):
        from hivefirm.inventory.doctype.stock_surplus import stock_surplus_form as form

        form.check_on_post(self)

    def validate(self):
        from hivefirm.inventory.doctype.stock_surplus import stock_surplus_form as form

        # SKL-031: required fields, ownership of the references, amount = qty × price (checked before it is rewritten)
        form.check_header(self)
        form.check_rows(self)
        # SKL-030: serial numbers refer only to the rows with the serial accounting; the amounts and the total are recalculated
        form.validate_serial_rows(self)
        for row in self.get("inventory") or []:
            row.amount = round(float(row.qty or 0) * float(row.price or 0), 2)
        form.calc_stock_surplus_totals(self)
