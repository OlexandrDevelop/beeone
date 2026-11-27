# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sick Leave (T-2559): the benefit of temporary incapacity by the average pay (ПКМУ № 1266), the employer's 5 days and
the part of the Pension Fund, by months.

Source of truth: docs/зарплата/лікарняний.md. The posted document writes no register: the timesheet, the salary of the
worked time and the Payroll Accrual read it (hivefirm.payroll.absences). T-2576: the state of the claim to the Pension
Fund («Заява-розрахунок ПФУ») is kept after posting.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for
from hivefirm.payroll import absences
from hivefirm.payroll.doctype.vacation.vacation import check_header

DEFAULT_PREFIX = "ЛН"


class SickLeave(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user
        if self.insurance_years in (None, "") and self.employee:
            # the insured years of the previous sick leave of the employee
            self.insurance_years = frappe.db.get_value(
                "Sick Leave", {"employee": self.employee, "docstatus": 1}, "insurance_years", order_by="date_from desc"
            )

    def validate(self):
        check_header(self)
        if self.sick_kind in ("illness", "injury") and (self.insurance_years or 0) < 0:
            frappe.throw(_("Вкажіть страховий стаж"))
        # every save calculates again; the rows of the period entered by hand are kept
        absences.calculate_sick(self)
        absences.warn_missing(self)

    def recalculate(self):
        absences.calculate_sick(self)

    def _check_before_post(self):
        absences.check_posting(self)
        if not self.average_daily:
            frappe.throw(_("Не вдалося розрахувати середній заробіток: заповніть заробіток вручну"))
        super()._check_before_post()

    def on_submit(self):
        # «Заява-розрахунок ПФУ» (T-2576): the fund pays the days from the 6th; the accountant then marks filed / paid
        self.db_set("pfu_status", "to_file" if (self.fund_days or 0) > 0 else "not_needed", update_modified=False)

    def _check_before_unpost(self):
        absences.check_not_accrued(self)
        super()._check_before_unpost()
