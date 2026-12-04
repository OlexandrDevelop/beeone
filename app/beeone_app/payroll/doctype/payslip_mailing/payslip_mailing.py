# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Надсилання розрахункових листків» (T-2592): the journal of the payslips sent by e-mail — to whom, when, the error.
Rows are written by beeone_app.payroll.payslip_mailing only (docs/зарплата/звіт-розрахунковий-листок.md)."""

import frappe
from frappe import _
from frappe.model.document import Document


class PayslipMailing(Document):
    def validate(self):
        if not self.flags.from_mailing:
            frappe.throw(_("Журнал надсилання розрахункових листків заповнюється лише командою надсилання"))
