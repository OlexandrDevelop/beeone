# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Cash Forecast Settings: the switches and the parameters of the automatic sources of the payment forecast."""

import frappe
from frappe import _
from frappe.model.document import Document


class CashForecastSettings(Document):
    def validate(self):
        for field, low, high in (("salary_day", 1, 28), ("advance_day", 0, 28), ("lease_payment_day", 1, 28)):
            if not low <= int(self.get(field) or 0) <= high:
                frappe.throw(_("День місяця має бути від {0} до {1}").format(low, high))
        if int(self.max_delay_days or 0) < 0 or int(self.alert_days or 0) < 1:
            frappe.throw(_("Некоректна затримка або горизонт перевірки"))
