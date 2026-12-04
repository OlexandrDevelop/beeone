# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Enterprise Resource catalog (ROB-003).

Deferred until their objects exist: Resource Load register checks (delete ban,
future-load warning), predefined schedule, «Бачити розцінки» right, use_payroll gate.
"""

import frappe
from frappe import _
from frappe.utils import get_datetime

from beeone_app.core.catalog import HiveFirmCatalog

CAPACITY_MAX = 99


class EnterpriseResource(HiveFirmCatalog):
    """Resource of the enterprise: employee, equipment, workplace or room."""

    def autoname(self):
        # code is read-only: a copied document (copy_doc keeps no_copy fields) gets a new one
        self.code = None
        self.assign_code()
        self.name = self.code

    def before_insert(self):
        self.assign_code()

    def validate(self):
        super().validate()
        self.assign_code()
        self.validate_kind()
        self.apply_employee()
        self.validate_title()
        self.validate_schedule()
        self.validate_department()
        self.validate_capacity()
        self.validate_cost()
        self.validate_unavailability()

    def assign_code(self):
        if self.code:
            return
        codes = frappe.get_all(
            "Enterprise Resource",
            filters={"code": ["is", "set"]},
            pluck="code",
            order_by="code desc",
            limit_page_length=50,
        )
        numbers = [int(c) for c in codes if str(c).isdigit()]
        self.code = f"{(max(numbers) if numbers else 0) + 1:09d}"

    def validate_kind(self):
        if not self.resource_kind:
            return
        kind = frappe.db.get_value(
            "Resource Kind", self.resource_kind, ["deletion_mark", "resource_type"], as_dict=True
        )
        if kind and kind.deletion_mark and self.has_value_changed("resource_kind"):
            frappe.throw(
                _("Вид ресурсу „{0}“ позначений на видалення").format(self.resource_kind),
                title=_("Enterprise Resource"),
            )
        self._resource_type = kind.resource_type if kind else None

    def apply_employee(self):
        if getattr(self, "_resource_type", None) != "employee":
            self.employee = None
            return
        if not self.employee:
            frappe.throw(
                _("Для ресурсу типу „Співробітник“ вкажіть співробітника"),
                title=_("Enterprise Resource"),
            )
        employee = frappe.db.get_value(
            "Employee", self.employee, ["title", "department"], as_dict=True
        )
        if employee:
            if not (self.title or "").strip():
                self.title = employee.title
            if not self.department and employee.department:
                self.department = employee.department
        other = frappe.db.get_value(
            "Enterprise Resource",
            {"employee": self.employee, "name": ["!=", self.name or ""], "deletion_mark": 0},
            "name",
        )
        if other:
            frappe.throw(
                _("Співробітник „{0}“ уже закріплений за ресурсом „{1}“").format(self.employee, other),
                title=_("Enterprise Resource"),
            )
        self.capacity = 1

    def validate_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено найменування"), title=_("Enterprise Resource"))
        self.title = title
        if self.deletion_mark:
            return
        if frappe.db.exists(
            "Enterprise Resource",
            {"title": title, "name": ["!=", self.name or ""], "deletion_mark": 0},
        ):
            frappe.throw(
                _("Ресурс „{0}“ уже існує").format(title), title=_("Enterprise Resource")
            )

    def validate_schedule(self):
        if self.work_schedule and self.has_value_changed("work_schedule"):
            if frappe.db.get_value("Work Schedule", self.work_schedule, "deletion_mark"):
                frappe.throw(
                    _("Графік „{0}“ позначений на видалення").format(self.work_schedule),
                    title=_("Enterprise Resource"),
                )

    def validate_department(self):
        if self.department:
            unit_type = frappe.db.get_value("Business Unit", self.department, "unit_type")
            if unit_type != "department":
                frappe.throw(
                    _("Структурна одиниця „{0}“ не є підрозділом").format(self.department),
                    title=_("Enterprise Resource"),
                )

    def validate_capacity(self):
        capacity = self.capacity or 0
        if capacity < 1:
            frappe.throw(_("Потужність має бути не менше 1"), title=_("Enterprise Resource"))
        if capacity > CAPACITY_MAX:
            frappe.throw(
                _("Потужність має бути не більше {0}").format(CAPACITY_MAX),
                title=_("Enterprise Resource"),
            )

    def validate_cost(self):
        if (self.cost_per_hour or 0) < 0:
            frappe.throw(
                _("Вартість години не може бути від’ємною"), title=_("Enterprise Resource")
            )

    def validate_unavailability(self):
        for row in self.unavailability or []:
            if get_datetime(row.date_to) <= get_datetime(row.date_from):
                frappe.throw(
                    _("Рядок {0}: кінець періоду недоступності має бути пізніше початку").format(row.idx),
                    title=_("Enterprise Resource"),
                )
