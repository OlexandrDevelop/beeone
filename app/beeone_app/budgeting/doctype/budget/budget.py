# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Budget document (BUD-010): structure and numbering.

The budget register movements are in budget_movements.py (T-2262); totals and period checks are later tasks.
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "БЮ"


class Budget(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from beeone_app.budgeting.doctype.budget import budget_checks

        budget_checks.check_periods(self)
        budget_checks.calculate_totals(self)

    def before_submit(self):
        from beeone_app.budgeting.doctype.budget import budget_movements as movements

        movements.ensure_movement_registers()
        movements.check_post(self)
        self.state = "approved"

    def before_update_after_submit(self):
        from beeone_app.budgeting.doctype.budget import budget_movements as movements

        movements.check_post(self)

    def on_cancel(self):
        self.db_set("state", "draft", update_modified=False)

    def make_movements(self):
        from beeone_app.budgeting.doctype.budget import budget_movements as movements

        return movements.make_movements(self)
