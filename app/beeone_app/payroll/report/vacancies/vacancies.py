# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Вакансії» (T-2595): the staff units of the staffing table in force on a date against the occupied ones.

Source of truth: docs/зарплата/звіт-вакансії.md; the counting is in beeone_app.payroll.staffing.
"""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate, today

from beeone_app.payroll.staffing import vacancies


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.organization:
        frappe.throw(_("Не заповнено параметр звіту: Організація"))
    on_date = getdate(filters.date or today())
    vacant_only = int(filters.vacant_only if filters.vacant_only is not None else 1)
    name, rows = vacancies(filters.organization, on_date, filters.department, vacant_only=bool(vacant_only))
    message = None
    if not name:
        message = _("На {0} немає затвердженого штатного розпису").format(formatdate(on_date, "dd.mm.yyyy"))
    return columns(), rows, message


def columns():
    return [
        {"fieldname": "department", "label": _("Department"), "fieldtype": "Link", "options": "Business Unit", "width": 180},
        {"fieldname": "position", "label": _("Position"), "fieldtype": "Link", "options": "Position", "width": 200},
        {"fieldname": "staff_units", "label": _("Staff Units"), "fieldtype": "Float", "precision": 2, "width": 110},
        {"fieldname": "occupied", "label": _("Occupied"), "fieldtype": "Float", "precision": 2, "width": 100},
        {"fieldname": "vacant", "label": _("Vacant"), "fieldtype": "Float", "precision": 2, "width": 100},
        {"fieldname": "salary", "label": _("Salary"), "fieldtype": "Currency", "width": 110},
        {"fieldname": "salary_max", "label": _("Salary Up To"), "fieldtype": "Currency", "width": 110},
        {"fieldname": "staffing_table", "label": _("Staffing Table"), "fieldtype": "Link", "options": "Staffing Table",
         "width": 140},
    ]
