# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Position catalog (ZAR-006)."""

import frappe
from frappe.model.naming import getseries

from hivefirm.core.catalog import HiveFirmCatalog


class Position(HiveFirmCatalog):
    """Position directory entry."""

    def autoname(self):
        if not self.code:
            self.code = getseries("POS", 6)
        self.name = self.code
