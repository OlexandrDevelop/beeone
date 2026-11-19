# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Commission Agent Report document (PRD-011): structure and numbering.

Totals calculation, checks, posting and register movements are added by later tasks.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ЗК"


class CommissionAgentReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        from hivefirm.sales.doctype.commission_agent_report.commission_agent_report_movements import make_movements

        return make_movements(self)
