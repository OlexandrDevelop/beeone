# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Vacation (T-2559): the kind, the dates and the vacation pay by the average pay (ПКМУ № 100) by months.

Source of truth: docs/зарплата/відпустка.md. The posted document writes no register: the timesheet, the salary of the
worked time and the Payroll Accrual read it (beeone_app.payroll.absences).
"""

import frappe
from frappe import _

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.payroll import absences

DEFAULT_PREFIX = "ВП"


def check_header(doc):
    from beeone_app.company.settings import is_enabled

    if not is_enabled("use_payroll"):
        frappe.throw(_("Зарплату вимкнено в налаштуваннях обліку"))
    absences.check_dates(doc)


class Vacation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user

    def validate(self):
        check_header(self)
        # every save calculates again; the rows of the period entered by hand are kept
        absences.calculate_vacation(self)
        absences.warn_missing(self)

    def recalculate(self):
        absences.calculate_vacation(self)

    def _check_before_post(self):
        absences.check_posting(self)
        if self.vacation_kind in absences.PAID_VACATIONS and not self.average_daily:
            frappe.throw(_("Не вдалося розрахувати середній заробіток: заповніть заробіток вручну"))
        super()._check_before_post()

    def _check_before_unpost(self):
        absences.check_not_accrued(self)
        super()._check_before_unpost()


@frappe.whitelist()
def calculate(doc):
    """«Розрахувати»: the average and the amounts of an unsaved form; the rows entered by hand are kept."""
    doc = frappe.get_doc(frappe.parse_json(doc) if isinstance(doc, str) else doc)
    doc.check_permission("write" if not doc.is_new() else "create")
    check_header(doc)
    getattr(doc, "recalculate")()
    absences.warn_missing(doc)
    return doc.as_dict()
