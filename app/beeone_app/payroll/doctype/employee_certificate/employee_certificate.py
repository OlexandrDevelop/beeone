# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Довідки працівникам» (T-2593): the journal of the income certificates and the certificates of employment.

Source: docs/зарплата/довідки-працівникам.md. The data and the print contexts are in beeone_app.payroll.certificates.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, formatdate, get_first_day, getdate

from beeone_app.payroll import certificates as c


class EmployeeCertificate(Document):
    def validate(self):
        if not self.certificate_date:
            frappe.throw(_("Не заповнено дату довідки"))
        if not self.employee:
            frappe.throw(_("Не заповнено співробітника"))
        self.organization = frappe.db.get_value("Employee", self.employee, "organization")
        if self.certificate_kind == "income":
            self._check_period()
            self.show_salary = 0
        else:
            self.variant = None
            self.period_from = self.period_to = None
            c.employment_state(self.employee, self.certificate_date)  # throws when not hired on the date
        if not self.purpose:
            self.purpose = c.PURPOSES.get(self.variant) or c.PURPOSES["other"]
        if self.is_new():
            self.issued_by = frappe.session.user
            self.number = self._next_number()
        self.title = _("Довідка № {0} від {1} — {2}").format(
            self.number, formatdate(self.certificate_date, "dd.mm.yyyy"),
            frappe.db.get_value("Employee", self.employee, "title") or self.employee)

    def _check_period(self):
        self.variant = self.variant or "other"
        month = get_first_day(getdate(self.certificate_date))
        if not self.period_from and not self.period_to:
            self.period_from, self.period_to = c.default_period(self.variant, self.certificate_date)
        if not self.period_from or not self.period_to:
            frappe.throw(_("Не заповнено період довідки"))
        self.period_from = get_first_day(getdate(self.period_from))
        self.period_to = get_first_day(getdate(self.period_to))
        if self.period_from > self.period_to:
            frappe.throw(_("Початок періоду пізніше за кінець"))
        if self.period_to > month:
            frappe.throw(_("Період довідки не може бути пізніше за місяць довідки"))
        if add_months(self.period_from, c.MAX_MONTHS) <= self.period_to:
            frappe.throw(_("Період довідки — не більше {0} місяців").format(c.MAX_MONTHS))

    def _next_number(self):
        """Next number in the organization and the year of the certificate date; the organization row serializes it."""
        frappe.db.sql('select name from "tabOrganization" where name = %s for update', (self.organization,))
        year = getdate(self.certificate_date).year
        last = frappe.db.sql(
            '''select max(number) from "tabEmployee Certificate"
            where organization = %s and certificate_date between %s and %s''',
            (self.organization, f"{year}-01-01", f"{year}-12-31"),
        )[0][0]
        return int(last or 0) + 1

    def on_trash(self):
        frappe.throw(_("Довідку журналу не можна видалити: нумерація журналу безперервна"))
