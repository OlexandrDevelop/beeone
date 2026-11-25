# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Індекси споживчих цін» (T-2547): the monthly CPI for the indexation of the salary (docs/зарплата/індексація.md)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class ConsumerPriceIndex(Document):
    def _set_month(self):
        if self.month:
            self.month = getdate(self.month).replace(day=1)
            self.month_key = self.month.strftime("%Y-%m")

    def autoname(self):
        self._set_month()
        if not self.month_key:
            frappe.throw(_("Не заповнено місяць"), frappe.MandatoryError)
        self.name = self.month_key

    def validate(self):
        self._set_month()
        if not 0.5 < flt(self.index_value) < 2:
            frappe.throw(_("Індекс задається відношенням до попереднього місяця, наприклад 1,012 для 101,2 %"), frappe.ValidationError)
