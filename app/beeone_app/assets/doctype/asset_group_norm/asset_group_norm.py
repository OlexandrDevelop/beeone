# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Asset Group Norm: the register of the norms of the fixed asset groups by ПКУ (T-2828).

A record is valid from its date: the minimum useful life of the tax depreciation (ст. 138.3.3) and the cost threshold of
a fixed asset (ст. 14.1.138, 20 000 грн). The initial values are `beeone_app.assets.enums.TAX_FIXED_GROUPS`; the
register overrides them (docs/майно/необоротні-активи.md › А1, А4)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from beeone_app.assets import enums


class AssetGroupNorm(Document):
    def validate(self):
        if self.tax_group not in enums.ids("tax_fixed_group"):
            frappe.throw(_("Невідома група ОЗ за ПКУ"))
        if int(self.min_life_months or 0) < 0 or int(self.useful_life_months or 0) < 0 or flt(self.cost_threshold) < 0:
            frappe.throw(_("Строки й поріг вартості не можуть бути відʼємними"))
        duplicate = frappe.db.exists(
            "Asset Group Norm",
            {"tax_group": self.tax_group, "valid_from": getdate(self.valid_from), "name": ("!=", self.name or "")},
        )
        if duplicate:
            frappe.throw(_("Норма групи на цю дату вже є"))
