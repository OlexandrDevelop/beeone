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
            self.code = "АВ" + getseries("АВ", 9 - len("АВ"))
        self.name = self.code

    def validate(self):
        super().validate()
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self._check_driver()

    def _check_driver(self):
        """A driver marked for deletion cannot be chosen; an already stored choice stays."""
        if not self.driver:
            return
        if not self.is_new() and frappe.db.get_value(self.doctype, self.name, "driver") == self.driver:
            return
        if frappe.db.get_value("Driver", self.driver, "deletion_mark"):
            frappe.throw(_("Елемент „{0}“ позначено на видалення").format(self.driver))
