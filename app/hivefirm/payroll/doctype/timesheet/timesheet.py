# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Timesheet document (ZAR-037): structure, numbering and rights only.

Header behaviour is ZAR-038, rows ZAR-039, fill algorithms ZAR-040/041, checks on posting ZAR-042.
The document has no movements.
"""

import frappe
from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ТБ"
WORKED = "worked"


class Timesheet(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        # the total is counted by the system, never taken from the form
        self.total_hours = flt(
            sum(flt(row.hours) for row in self.days or [] if row.mark == WORKED), 2
        )

    def make_movements(self) -> dict[str, list[dict]]:
        return {}
