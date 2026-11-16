# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Time Sheet Entry document (ROB-007): structure, numbering, checks, totals.

Register movements, closed-period, daily-total on submit, order and payroll checks are added with the
objects they need.
"""

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for
from hivefirm.payroll.doctype.employee.employee import _own_card_only

DEFAULT_PREFIX = "ОЧ"


def permission_query_conditions(user=None):
    """The employee role without a wider role sees only documents of its own employee."""
    user = user or frappe.session.user
    if _own_card_only(user):
        return (
            "`tabTime Sheet Entry`.`employee` in "
            f"(select `name` from `tabEmployee` where `user` = {frappe.db.escape(user)})"
        )
    return ""


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if _own_card_only(user) and doc.get("employee"):
        return frappe.db.get_value("Employee", doc.get("employee"), "user") == user
    return True


class TimeSheetEntry(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        try:
            self.check_enabled()
            self.check_department()
            self.check_rows()
        except frappe.ValidationError:
            # a rejected save must not make the loaded copy look stale when the user corrects it and saves again
            if self.get("_original_modified"):
                self.modified = self._original_modified
            raise
        self.recalculate()

    def before_submit(self):
        if not self.entries:
            frappe.throw(_("Не заповнено список „Час“"))

    def check_enabled(self):
        if not frappe.db.get_single_value("HiveFirm Settings", "use_time_tracking"):
            frappe.throw(_("Облік робочого часу вимкнено в налаштуваннях обліку"))

    def check_department(self):
        if self.department and frappe.db.get_value("Business Unit", self.department, "unit_type") != "department":
            frappe.throw(_("Структурна одиниця „{0}“ не є підрозділом").format(self.department))

    def check_rows(self):
        for row in self.entries:
            if not 0 < flt(row.hours) <= 24:
                frappe.throw(_("Години в рядку {0} мають бути більшими за нуль і не більшими за 24").format(row.idx))
            if frappe.db.get_value("Work Kind", row.work_kind, "is_group"):
                frappe.throw(_("Вид робіт „{0}“ (рядок {1}) — група").format(row.work_kind, row.idx))
            if not row.customer_order:
                row.is_billable = 0

    def recalculate(self):
        self.total_hours = round(sum(flt(row.hours) for row in self.entries), 2)
