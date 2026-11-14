# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Work Schedule catalog (ZAR-015)."""

import frappe
from frappe.model.naming import getseries

from hivefirm.core.catalog import HiveFirmCatalog


class WorkSchedule(HiveFirmCatalog):
    """Work Schedule directory entry."""

    def autoname(self):
        if not self.code:
            self.code = getseries("WS", 7)
        self.name = self.code
