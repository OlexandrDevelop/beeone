# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sick Leave (T-2559): the benefit of temporary incapacity by the average pay (ПКМУ № 1266), the employer's 5 days and
the part of the Pension Fund, by months.

Source of truth: docs/зарплата/лікарняний.md. The posted document writes no register: the timesheet, the salary of the
worked time and the Payroll Accrual read it (beeone_app.payroll.absences). T-2576: the state of the claim to the Pension
Fund («Заява-розрахунок ПФУ») is kept after posting.
"""

import frappe
from frappe import _

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.payroll import absences
from beeone_app.payroll.doctype.vacation.vacation import check_header

DEFAULT_PREFIX = "ЛН"


class SickLeave(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user

    def validate(self):
        check_header(self)
        if self.sick_kind in absences.SERVICE_KINDS and (self.insurance_years or 0) < 0:
            frappe.throw(_("Вкажіть страховий стаж"))
        # every save calculates again; the rows of the period entered by hand are kept
        absences.calculate_sick(self)
        absences.warn_missing(self)

    def recalculate(self):
        absences.calculate_sick(self)

    def _check_before_post(self):
        if self.get("continuation_of"):
            self.flags.posting_continuation = True
            absences.calculate_sick(self)  # T-3032: the primary sheet must be posted; its average is taken again
        if self.sick_kind != "work_injury" and not self.get("recent_service_confirmed"):
            from beeone_app.payroll.sick_insurance import service_message

            message, args = service_message(self)
            frappe.throw(_(message).format(*args))
        absences.check_posting(self)
        if not self.average_daily:
            frappe.throw(_("Не вдалося розрахувати середній заробіток: заповніть заробіток вручну"))
        super()._check_before_post()

    def on_submit(self):
        # «Заява-розрахунок ПФУ» (T-2576): the fund pays its days (T-2829: from the 1st for a work injury, care, quarantine)
        self.db_set("pfu_status", "to_file" if (self.fund_days or 0) > 0 else "not_needed", update_modified=False)

    def _check_before_unpost(self):
        absences.check_not_accrued(self)
        super()._check_before_unpost()
