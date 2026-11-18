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

    def validate(self):
        from hivefirm.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import (
            validate_condition_columns,
            validate_employee_rows,
        )

        # rows: the date defaults to the document date; employee checks (ZAR-022)
        for row in self.get("employees") or []:
            if not row.get("effective_date"):
                row.effective_date = self.posting_date
        validate_employee_rows(self)
        validate_condition_columns(self)

    def make_movements(self) -> dict[str, list[dict]]:
        return {}
