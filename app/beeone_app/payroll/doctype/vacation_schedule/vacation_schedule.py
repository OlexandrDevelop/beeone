# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Графік відпусток» (T-2560): the plan of the annual vacations of a year; not posted, saved and printed.

Source of truth: docs/зарплата/графік-відпусток.md.
"""

from datetime import date

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ГВ"


class VacationSchedule(Document):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        if not self.year:
            self.year = getdate(self.posting_date or frappe.utils.today()).year + 1

    def validate(self):
        first, last = date(int(self.year), 1, 1), date(int(self.year), 12, 31)
        periods: dict = {}
        for row in self.get("rows") or []:
            row.days = 0
            if not (row.date_from and row.date_to):
                continue
            start, end = getdate(row.date_from), getdate(row.date_to)
            if start > end or start < first or end > last:
                frappe.throw(_("Дати відпустки поза роком графіка"))
            row.days = (end - start).days + 1
            for other in periods.get(row.employee, []):
                if start <= other[1] and end >= other[0]:
                    title = frappe.db.get_value("Employee", row.employee, "title") or row.employee
                    frappe.throw(_("Відпустки співробітника „{0}“ перетинаються").format(title))
            periods.setdefault(row.employee, []).append((start, end))


@frappe.whitelist()
def fill(organization, year):
    """«Заповнити»: a row for each employee working on 1 January of the year, with the balance on that day."""
    from beeone_app.payroll.employee_history import state_on
    from beeone_app.payroll.vacation_balance import balance

    frappe.has_permission("Vacation Schedule", "create", throw=True)
    day = date(int(year), 1, 1)
    rows = []
    for emp in frappe.get_list("Employee", filters={"organization": organization, "deletion_mark": 0}, fields=["name", "title"], order_by="title"):
        state = state_on(emp.name, day)
        if state and state["is_working"]:
            rows.append({"employee": emp.name, "balance": balance(emp.name, day)["balance"]})
    return rows
