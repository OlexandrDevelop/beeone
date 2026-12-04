# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Count document, «Інвентаризація майна» (MAI-009): structure, numbering, rights.

Header and row behavior, checks and fill commands are added by later tasks.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ІМ"


class AssetCount(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_quantities()
        self.calculate()

    def check_quantities(self):
        for row in self.get("assets") or []:
            if flt(row.accounting_qty) not in (0, 1) or flt(row.actual_qty) not in (0, 1):
                frappe.throw(_("Фактична наявність має бути 0 або 1"), frappe.ValidationError)

    def calculate(self):
        """А1 and the totals: deviation = actual − accounting; the amount only for a shortage (a surplus is valued at the
        acquisition); shortage_total = Σ |deviation_amount| of the shortages, surplus_total = Σ of the surpluses (0)."""
        shortage = surplus = 0.0
        for row in self.get("assets") or []:
            row.deviation_qty = flt(row.actual_qty) - flt(row.accounting_qty)
            row.deviation_amount = round(row.deviation_qty * flt(row.residual_value), 2) if row.deviation_qty < 0 else 0
            if row.deviation_qty < 0:
                shortage += abs(row.deviation_amount)
            elif row.deviation_qty > 0:
                surplus += row.deviation_amount
        self.shortage_total = round(shortage, 2)
        self.surplus_total = round(surplus, 2)
