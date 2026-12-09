# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class HireTransferDismissalWithholding(Document):
    """Row of the table «Утримання і внески» of Hire Transfer Dismissal (T-2738): what payroll applies to an employee of
    the order by law and by the planned kinds — ПДФО, військовий збір, ЄСВ, індексація — with the rate on the effective
    date and its basis. Filled by the document; the accountant may correct only the rate, the row then gets is_manual and
    payroll takes that rate (`beeone_app.payroll.hr_rates.manual_rate`)."""
