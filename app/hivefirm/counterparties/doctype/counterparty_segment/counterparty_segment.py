# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty Segment catalog."""

import frappe

from hivefirm.core.catalog import HiveFirmCatalog


class CounterpartySegment(HiveFirmCatalog):
    """Flat catalog of counterparty segments with conditions and members."""

    def before_validate(self):
        # The author is filled automatically at the first write.
        if self.is_new() and not self.author:
            self.author = frappe.session.user
