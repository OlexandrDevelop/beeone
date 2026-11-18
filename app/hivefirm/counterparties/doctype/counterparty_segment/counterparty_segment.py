# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty Segment catalog."""

import frappe

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.counterparties import segment_fields


class CounterpartySegment(HiveFirmCatalog):
    """Flat catalog of counterparty segments with conditions and members."""

    def before_validate(self):
        # The author is filled automatically at the first write.
        if self.is_new() and not self.author:
            self.author = frappe.session.user

    def validate(self):
        super().validate()
        self._check_conditions()

    def _check_conditions(self):
        """Conditions are for a dynamic segment only (KNT-043); a static one loses them silently."""
        if self.segment_kind != "dynamic":
            self.set("conditions", [])
            return
        for row in self.get("conditions") or []:
            error = segment_fields.check_condition(row)
            if error:
                frappe.throw(error)
