# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Individual catalog (ZAR-002).

Name composition, age and tax id checks belong to ZAR-003..ZAR-005.
"""

from frappe.model.naming import getseries

from hivefirm.core.catalog import HiveFirmCatalog


class Individual(HiveFirmCatalog):
    """Individual (person) directory entry."""

    def autoname(self):
        self.code = getseries("INDIVIDUAL", 9)
        self.name = self.code

    def validate(self):
        super().validate()
        parts = (self.last_name, self.first_name, self.middle_name)
        self.full_name = " ".join(p.strip() for p in parts if p and p.strip())

    def set(self, key, value, as_value=False):
        # frappe.copy_doc copies no_copy fields and marks the copy with __islocal;
        # a copied person gets a new code (docs: «при копіюванні — новий»).
        super().set(key, value, as_value=as_value)
        if key == "__islocal" and value:
            super().set("code", None)
