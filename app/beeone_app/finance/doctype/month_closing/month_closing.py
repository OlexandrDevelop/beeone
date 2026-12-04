# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Month Closing document (FIN-002): structure; posting = running of the steps (docs/фінанси/закриття-місяця.md).

Posting runs the enabled steps in order (`finance.month_closing.runner`), cancel deletes the movements of all the steps.
"""

import frappe
from frappe.utils import get_first_day, get_last_day, getdate

from beeone_app.core.document import HiveFirmDocument

END_OF_DAY = "23:59:59"
DOCTYPE = "Month Closing"


def ensure_movement_registers():
    """Declare the registers the steps of the closing write (Document Movements); idempotent."""
    from beeone_app.finance.month_closing import ENTRY, LINE_REGISTERS
    from beeone_app.hooks import ensure_document_movements

    wanted = [register for register in (*LINE_REGISTERS, ENTRY) if frappe.db.exists("Register", register)]
    ensure_document_movements(DOCTYPE, wanted)


class MonthClosing(HiveFirmDocument):
    def validate(self):
        if self.period_month:
            self.period_month = get_first_day(getdate(self.period_month))
            self.posting_date = get_last_day(self.period_month)
            self.posting_time = END_OF_DAY
            self.lock_date_target = self.posting_date
            # the read-only field follows the accounting policy of the organization while the document is a draft (the Select default is its first option)
            if self.organization and (self.docstatus == 0 or not self.cost_method):
                from beeone_app.company.policy import cost_method_on_date

                self.cost_method = cost_method_on_date(self.organization, self.period_month)
        if not self.closing_state:
            self.closing_state = "not_started"
        from beeone_app.finance.month_closing import ledger_transfer

        ledger_transfer.validate(self)
        if self.docstatus == 0 and self.organization:
            from beeone_app.finance.month_closing import runner

            runner.fill_steps(self)

    # ---------------------------------------------------------------- posting

    def _check_before_unpost(self):
        from beeone_app.finance.month_closing import runner

        runner.check_next_month_open(self)
        # the lock set by this closing does not stop its own cancel
        if not (self.lock_date_target and runner.row_of(self, "lock").step_state == "done"):
            super()._check_before_unpost()

    def _post_movements(self):
        """Posting = «Виконати закриття»: all the enabled steps in order (reposting runs them all again), then
        «Передати в бухоблік»: the ledger closing of the month is posted."""
        from beeone_app.finance.month_closing import ledger_transfer, runner

        runner.run(self)
        ledger_transfer.transfer(self)

    def _unpost_movements(self):
        """Cancel = «Скасувати закриття»: the ledger closing it passed is cancelled, the movements of all the steps are
        deleted, the lock date is returned."""
        from beeone_app.finance.month_closing import ledger_transfer, runner

        ledger_transfer.cancel(self)
        runner.cancel(self)

    @frappe.whitelist()
    def run_step(self, step):
        """«Виконати» of a step of the posted closing."""
        self.check_permission("submit")
        from beeone_app.finance.month_closing import runner

        return runner.run_step(self, step)

    @frappe.whitelist()
    def cancel_step(self, step):
        """«Скасувати» of a step: it and the later done steps are cancelled."""
        self.check_permission("submit")
        from beeone_app.finance.month_closing import runner

        runner.cancel_step(self, step)
        return self.closing_state
