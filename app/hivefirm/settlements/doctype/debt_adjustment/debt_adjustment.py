# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Debt Adjustment document (VZR-006): structure and numbering.

Behaviour, checks and movements are added by later tasks.
"""

from frappe.utils import formatdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "КБ"


class DebtAdjustment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Коригування боргу {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"
