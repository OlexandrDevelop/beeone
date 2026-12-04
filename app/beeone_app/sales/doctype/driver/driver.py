# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Driver (довідник, перенесений з доробки 1С УТП)."""

import frappe
from frappe import _
from frappe.model.naming import getseries

from beeone_app.core.catalog import HiveFirmCatalog


class Driver(HiveFirmCatalog):
    def autoname(self):
        if not self.code:
            self.code = "ВД" + getseries("ВД", 9 - len("ВД"))
        self.name = self.code

    def validate(self):
        super().validate()
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
