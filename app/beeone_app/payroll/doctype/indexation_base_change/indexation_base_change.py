# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Зміна базового місяця індексації» (T-2547, as 1С «Изменение параметров расчета индексации по должностям»): the month
of the raise of the salary of a position (in a department); the index of the indexation is counted from the next month.
No movements: the indexation (beeone_app/payroll/calc/indexation.py) reads the posted documents."""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "БМІ"


class IndexationBaseChange(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user

    def validate(self):
        seen = set()
        for row in self.get("positions") or []:
            row.change_date = getdate(row.change_date).replace(day=1) if row.change_date else row.change_date
            key = (row.department or "", row.position)
            if key in seen:
                frappe.throw(_("Посада повторюється (рядок {0})").format(row.idx), frappe.ValidationError)
            seen.add(key)

    def before_submit(self):
        if not self.get("positions"):
            frappe.throw(_("Не заповнено список посад"), frappe.ValidationError)

    def make_movements(self):
        return {}
