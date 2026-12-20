# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Commission Agent Report document (PRD-011): structure and numbering.

Totals calculation, checks, posting and register movements are added by later tasks.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ЗК"


class CommissionAgentReport(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        # А12: the server counts the rows and the totals again before the save
        from beeone_app.sales.doctype.commission_agent_report.commission_agent_report_form import recalculate

        recalculate(self)

    def validate(self):
        from beeone_app.sales.doctype.commission_agent_report.commission_agent_report_form import check_shipment_dates

        check_shipment_dates(self)

    def make_movements(self):
        from beeone_app.sales.doctype.commission_agent_report.commission_agent_report_movements import make_movements

        from beeone_app.finance.management_documents import with_management

        return with_management(self, make_movements(self))
