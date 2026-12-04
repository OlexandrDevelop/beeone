# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Position catalog (ZAR-006)."""

import re

import frappe
from frappe import _
from frappe.model.naming import getseries

from beeone_app.core.catalog import HiveFirmCatalog


class Position(HiveFirmCatalog):
    """Position directory entry."""

    def autoname(self):
        if not self.code:
            self.code = getseries("POS", 6)
        self.name = self.code

    def validate(self):
        super().validate()
        self._check_title_unique()
        self._check_kp_code()
        self._warn_if_occupied()

    def _check_title_unique(self):
        if not self.title or self.deletion_mark:
            return
        filters = {"title": self.title, "deletion_mark": 0}
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if frappe.db.exists("Position", filters):
            frappe.throw(_("Посада „{0}“ уже існує").format(self.title))

    def _check_kp_code(self):
        if self.kp_code and not re.fullmatch(r"\d{4}(\.\d)?", self.kp_code):
            frappe.throw(_("Код за КП має складатися з цифр"))

    def _warn_if_occupied(self):
        if not self.deletion_mark or self.is_new():
            return
        if frappe.db.get_value("Position", self.name, "deletion_mark"):
            return
        employees = frappe.get_all(
            "Employee History", filters={"position": self.name}, pluck="employee", distinct=True
        )
        for employee in employees:
            latest = frappe.get_all(
                "Employee History",
                filters={"employee": employee},
                fields=["position", "is_working"],
                order_by="period desc",
                limit=1,
            )
            if latest and latest[0].is_working and latest[0].position == self.name:
                frappe.msgprint(_("Посаду „{0}“ займають діючі співробітники").format(self.title))
                return
