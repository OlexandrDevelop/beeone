# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payroll Accrual document (ZAR-047): structure and numbering only.

Calculations, checks and movements are added by ZAR-048…ZAR-069.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

from hivefirm.payroll.doctype.payroll_accrual.payroll_accrual_form import month_start

DEFAULT_PREFIX = "НЗ"
TOTALS = ("total_accrued", "total_withheld", "total_net", "total_ssc")


class PayrollAccrual(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.pay_period = month_start(self.pay_period) if self.pay_period else self.pay_period
        self._check_pay_period()
        self._check_department()
        self._check_responsible()
        # the totals are counted by the system (ZAR-064), never taken from the form
        if self.is_new():
            for fieldname in TOTALS:
                self.set(fieldname, 0)

    def _check_pay_period(self):
        from hivefirm.company.settings import get_setting

        if not self.pay_period:
            return
        period = frappe.utils.getdate(self.pay_period)
        if not self.is_new():
            old = frappe.db.get_value(self.doctype, self.name, "pay_period")
            if old and frappe.utils.getdate(old) != period:
                frappe.throw(_("Місяць нарахування не можна змінювати після запису"), frappe.ValidationError)
            return
        today = frappe.utils.getdate(frappe.utils.nowdate())
        if period > frappe.utils.add_months(frappe.utils.get_first_day(today), 1):
            frappe.throw(_("Місяць нарахування не може бути пізніше наступного місяця"), frappe.ValidationError)
        start = get_setting("accounting_start_date")
        if start and period < frappe.utils.get_first_day(frappe.utils.getdate(start)):
            frappe.throw(_("Місяць нарахування раніше початку обліку"), frappe.ValidationError)
        locked = frappe.db.exists(
            "Period Lock",
            {
                "organization_type": "Organization",
                "organization": self.organization,
                "lock_date": [">=", frappe.utils.get_last_day(period)],
            },
        )
        if locked:
            frappe.throw(_("Місяць {0} закрито").format(period.strftime("%m.%Y")), frappe.ValidationError)

    def _check_department(self):
        if not self.department:
            return
        unit_type, title = frappe.db.get_value("Business Unit", self.department, ["unit_type", "title"])
        if unit_type != "department":
            frappe.throw(
                _("Структурна одиниця „{0}“ не є підрозділом").format(title or self.department),
                frappe.ValidationError,
            )

    def _check_responsible(self):
        if not self.responsible:
            return
        organization, dismissal = frappe.db.get_value(
            "Employee", self.responsible, ["organization", "dismissal_date"]
        )
        gone = dismissal and self.posting_date and frappe.utils.getdate(dismissal) < frappe.utils.getdate(self.posting_date)
        if organization != self.organization or gone:
            frappe.throw(
                _("Відповідальний має бути співробітником організації, діючим на дату документа"),
                frappe.ValidationError,
            )

    def make_movements(self):
        return {}
