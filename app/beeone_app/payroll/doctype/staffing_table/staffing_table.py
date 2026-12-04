# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Штатний розпис» (T-2595, as «Утверждение штатного расписания» of BAS ЗУП): the staff units and the salaries of the
positions of the organization from the effective date. No movements: the staffing table on a date is read from the
posted documents (beeone_app.payroll.staffing). Source of truth: docs/зарплата/штатний-розпис.md.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, formatdate, get_first_day, getdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Staffing Table"
DEFAULT_PREFIX = "ШР"
HEADER_LABELS = {"organization": "Організація", "effective_date": "Діє з"}


class StaffingTable(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user

    def validate(self):
        if not self.effective_date and self.posting_date:
            self.effective_date = add_months(get_first_day(getdate(self.posting_date)), 1)
        for fieldname, label in HEADER_LABELS.items():
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
        seen = set()
        for row in self.get("rows") or []:
            if not row.position:
                frappe.throw(_("Рядок {0}: не заповнено посаду").format(row.idx), frappe.MandatoryError)
            if flt(row.staff_units) <= 0:
                frappe.throw(_("Рядок {0}: кількість ставок має бути більшою за нуль").format(row.idx))
            if flt(row.salary) < 0 or flt(row.salary_max) < 0:
                frappe.throw(_("Рядок {0}: оклад не може бути від'ємним").format(row.idx))
            if flt(row.salary_max) and flt(row.salary_max) < flt(row.salary):
                frappe.throw(_("Рядок {0}: верхня межа окладу менша за нижню").format(row.idx))
            pair = (row.department or None, row.position)
            if pair in seen:
                frappe.throw(_("Посада „{0}“ у підрозділі „{1}“ повторюється").format(
                    frappe.db.get_value("Position", row.position, "title") or row.position,
                    (frappe.db.get_value("Business Unit", row.department, "title") if row.department else "") or ""))
            seen.add(pair)
            row.monthly_fund = flt(flt(row.staff_units) * flt(row.salary), 2)
        self.total_units = flt(sum(flt(r.staff_units) for r in self.get("rows") or []), 2)
        self.total_fund = flt(sum(flt(r.monthly_fund) for r in self.get("rows") or []), 2)

    def before_submit(self):
        if not self.get("rows"):
            frappe.throw(_("Не заповнено список „Посади“"), frappe.ValidationError)
        other = frappe.db.get_value(DOCTYPE, {"organization": self.organization, "docstatus": 1,
                                              "effective_date": getdate(self.effective_date), "name": ["!=", self.name]})
        if other:
            frappe.throw(_("Штатний розпис організації з {0} уже затверджено документом {1}").format(
                formatdate(self.effective_date, "dd.mm.yyyy"), other))

    def make_movements(self):
        return {}


@frappe.whitelist()
def rows_in_force(organization, on_date):
    """«Заповнити з чинного»: the rows of the staffing table in force on the date (a change starts from them)."""
    from beeone_app.payroll.staffing import table_on

    frappe.has_permission(DOCTYPE, "create", throw=True)
    name = table_on(organization, on_date)
    if not name:
        return []
    return [{"department": r.department, "position": r.position, "staff_units": r.staff_units, "salary": r.salary,
             "salary_max": r.salary_max, "note": r.note} for r in frappe.get_doc(DOCTYPE, name).rows]
