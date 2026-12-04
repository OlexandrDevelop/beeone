# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Business Trip (T-2561): the place, the purpose, the dates and the pay of the working days by the average of 2 months
(ПКМУ № 100); the advance report with the daily allowance on its basis.

Source of truth: docs/зарплата/відрядження.md. The posted document writes no register: the timesheet, the salary of
the worked time and the Payroll Accrual read it (beeone_app.payroll.absences).
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.payroll import absences
from beeone_app.payroll.doctype.vacation.vacation import check_header

DEFAULT_PREFIX = "ВД"
ALLOWANCE_SHARE = 0.1  # of the minimum wage: the daily allowance without PIT in Ukraine (ПКУ п. 140.1.7)


def default_allowance(on_date):
    from frappe.utils import getdate

    from beeone_app.payroll.rates import rate_for_month

    day = getdate(on_date)
    try:
        return flt(flt(rate_for_month("ssc", day.year, day.month).get("min_base")) * ALLOWANCE_SHARE, 2)
    except Exception:
        return 0


class BusinessTrip(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user
        if not self.daily_allowance and self.date_from:
            self.daily_allowance = default_allowance(self.date_from)

    def validate(self):
        check_header(self)
        # every save calculates again; the rows of the period entered by hand are kept
        absences.calculate_trip(self)
        absences.warn_missing(self)

    def recalculate(self):
        absences.calculate_trip(self)

    def _check_before_post(self):
        absences.check_posting(self)
        if self.working_days and not self.average_daily:
            frappe.throw(_("Не вдалося розрахувати середній заробіток: заповніть заробіток вручну"))
        super()._check_before_post()

    def _check_before_unpost(self):
        absences.check_not_accrued(self)
        super()._check_before_unpost()


@frappe.whitelist()
def make_expense_report(source_name, target_doc=None):
    """«Авансовий звіт» on the basis of the trip (відрядження.md, «Введення на підставі»): a draft with the daily allowance."""
    trip = frappe.get_doc("Business Trip", source_name)
    trip.check_permission("read")
    report = frappe.new_doc("Expense Report")
    report.organization = trip.organization
    report.advance_holder = trip.employee
    report.expense_purpose = (_("Відрядження: {0}, {1}").format(trip.destination, (trip.purpose or "").strip()))[:140]
    amount = flt(flt(trip.daily_allowance) * (trip.days or 0), 2)
    if amount:
        report.append("expenses", {
            "description": _("Добові з {0} по {1}").format(formatdate(trip.date_from, "dd.mm.yyyy"), formatdate(trip.date_to, "dd.mm.yyyy")),
            "amount": amount, "vat_amount": 0, "total": amount,
        })
    return report
