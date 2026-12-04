# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Ledger Period Closing document, «Закриття періоду (бухоблік)» (BUH-009): structure, numbering, rights.

BUH-118: posting = running of the steps К0…К5 (`closing.runner`), cancel, the checks, the commands of the form.
"""

import frappe
from frappe.utils import get_last_day

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.ledger.closing import worst_state

DEFAULT_PREFIX = "ЗПБ"
END_OF_DAY = "23:59:59"


def ensure_movement_registers():
    """Declare the register the steps К1…К5 write: the entries of the regulated ledger (Document Movements); idempotent."""
    from beeone_app.ledger.chart import LEDGER_ENTRY
    from beeone_app.hooks import ensure_document_movements

    if frappe.db.exists("Register", LEDGER_ENTRY):
        ensure_document_movements("Ledger Period Closing", [LEDGER_ENTRY])


class LedgerPeriodClosing(HiveFirmDocument):
    def _set_posting_moment(self):
        # the date is always the last day of the month, the time is the end of the day; the caller's values are ignored
        if self.period:
            self.posting_date = get_last_day(self.period)
            self.posting_time = END_OF_DAY

    def autoname(self):
        if not self.period:
            frappe.throw(frappe._("Місяць"), frappe.MandatoryError)
        self._set_posting_moment()
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user

    def validate(self):
        self._set_posting_moment()
        self.closing_state = worst_state(row.state for row in self.get("steps") or []) if self.get("steps") else None

        from beeone_app.ledger.closing import runner

        runner.check_unique(self)
        if not self.is_new() and self.docstatus == 0:
            runner.ensure_sequence()

    # ---------------------------------------------------------------- posting (BUH-118)

    def _check_before_post(self):
        from beeone_app.ledger.closing import runner

        if self.get("deletion_mark"):
            frappe.throw(frappe._("Документ позначено на видалення"))
        runner.check_period_open(self)

    def _check_before_unpost(self):
        from beeone_app.ledger.closing import runner

        runner.check_period_open(self)
        runner.check_next_month_open(self)

    def _post_movements(self):
        """Posting = «Виконати закриття»: all the steps in order (reposting runs them all again)."""
        from beeone_app.ledger.closing import runner

        runner.run(self)

    def _unpost_movements(self):
        """Cancel = «Скасувати закриття»: all the entries are deleted, the steps are «Не виконано»."""
        from beeone_app.ledger.closing import runner

        runner.cancel(self)

    @frappe.whitelist()
    def run_closing(self):
        """«Виконати закриття» of a posted document: the same as reposting."""
        self.check_permission("submit")
        self.repost()
        return self.closing_state

    @frappe.whitelist()
    def run_from_step(self, step):
        """«Виконати з кроку…»: the entries of this and the next steps are rebuilt."""
        self.check_permission("submit")
        from beeone_app.ledger.closing import runner

        return runner.run_from_step(self, step)

    @frappe.whitelist()
    def offer_lock_date(self):
        """The date the form offers after all the steps are done, or None."""
        from beeone_app.ledger.closing import runner

        return str(get_last_day(self.period)) if self.docstatus == 1 and runner.all_done(self) else None

    @frappe.whitelist()
    def set_lock_date(self):
        """«Так» on «Встановити дату заборони редагування на {дата}?»."""
        self.check_permission("submit")
        from beeone_app.ledger.closing import runner

        return runner.set_lock_date(self)
