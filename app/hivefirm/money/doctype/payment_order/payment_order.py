# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payment Order document, «Платіжне доручення» (GRO-014): structure, numbering, rights.

Field behaviour, checks and states are added by GRO-200…GRO-211. The document is not submittable and makes no movements.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПД"


class PaymentOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def _set_defaults(self):
        # an empty mandatory Select stays empty (and fails as mandatory) instead of taking its first option
        empty = [row for row in self.get("taxes") or [] if not row.get("charge_kind")]
        super()._set_defaults()
        for row in empty:
            row.charge_kind = None

    def before_insert(self):
        self.owner = frappe.session.user
