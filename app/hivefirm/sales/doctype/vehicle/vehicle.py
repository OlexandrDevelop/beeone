# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Vehicle (довідник, перенесений з доробки 1С УТП)."""

import frappe
from frappe import _
from frappe.model.naming import getseries

from hivefirm.core.catalog import HiveFirmCatalog


class Vehicle(HiveFirmCatalog):
    def autoname(self):
        if not self.code:
            self.code = getseries("АВ", 9 - len("АВ"))
        self.name = self.code

    def validate(self):
        super().validate()
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
