# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Hire Transfer Dismissal document (ZAR-020): structure, numbering and rights.

Header behaviour is in hire_transfer_dismissal_form.py (ZAR-021), rows ZAR-022/023, checks ZAR-024, movements ZAR-025, cancellation ZAR-026.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "КП"


class HireTransferDismissal(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self) -> dict[str, list[dict]]:
        return {}
