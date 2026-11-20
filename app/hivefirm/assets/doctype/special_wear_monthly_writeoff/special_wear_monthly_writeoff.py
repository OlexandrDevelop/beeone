# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Monthly Writeoff document, «Списання вартості спецодягу за місяць» (MAI-048): structure, numbering, rights.

Header behavior is in special_wear_monthly_writeoff_form.py (MAI-073); checks: end of month and one posted document per
organization and month (MAI-073). The calculation (А1, MAI-049) is in hivefirm.assets.special_wear; movements are not here.
"""

import frappe
from frappe import _
from frappe.utils import getdate

from hivefirm.assets.doctype.special_wear_monthly_writeoff import special_wear_monthly_writeoff_form as form
from hivefirm.assets import special_wear
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Special Wear Monthly Writeoff"
DEFAULT_PREFIX = "ВС"


class SpecialWearMonthlyWriteoff(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_month_end()

    def before_submit(self):
        self.check_one_per_month()
        self.fill()

    @frappe.whitelist()
    def fill(self):
        """Fill «Розрахунок» and `total_amount` by А1 (on posting and by the command «Заповнити»)."""
        if not self.posting_date or not self.organization:
            return self
        self.check_month_end()
        return special_wear.fill_monthly(self)

    def check_month_end(self):
        if self.posting_date and getdate(self.posting_date) != form.month_end(self.posting_date):
            frappe.throw(_("Списання вартості виконується на кінець місяця"), frappe.ValidationError)

    def check_one_per_month(self):
        if not self.posting_date or not self.organization:
            return
        first = getdate(self.posting_date).replace(day=1)
        other = frappe.db.get_value(
            DOCTYPE,
            {
                "docstatus": 1,
                "organization": self.organization,
                "posting_date": ["between", [first, form.month_end(self.posting_date)]],
                "name": ["!=", self.name],
            },
            "name",
        )
        if other:
            frappe.throw(
                _("За {0} списання вартості вже проведено: {1}").format(form.month_label(self.posting_date), other),
                frappe.ValidationError,
            )
