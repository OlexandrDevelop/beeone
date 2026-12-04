# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for Reporting Matrix: which report kind is required under a tax system (ZVT-007).

Single source of truth: docs/звітність/матриця-звітності.md.
Conditions by VAT / employees and the "Які звіти потрібні" algorithm belong to later tasks.
"""

import frappe
from frappe import _

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.tax_reporting import enums


class ReportingMatrix(HiveFirmCatalog):
    def validate(self):
        super().validate()
        self.validate_tax_system()
        self.validate_report_kind()
        self.validate_unique()

    def validate_tax_system(self):
        if not self.tax_system:
            frappe.throw(_("Не заповнено систему оподаткування"), frappe.ValidationError)
        if self.tax_system not in enums.ids("tax_system"):
            frappe.throw(_("Невідома система оподаткування: {0}").format(self.tax_system), frappe.ValidationError)

    def validate_report_kind(self):
        if not self.report_kind:
            frappe.throw(_("Не заповнено вид звіту"), frappe.ValidationError)

    def validate_unique(self):
        existing = frappe.db.get_value(
            self.doctype,
            {
                "tax_system": self.tax_system,
                "report_kind": self.report_kind,
                "name": ["!=", self.name or ""],
            },
            "name",
        )
        if existing:
            frappe.throw(
                _("Для системи оподаткування {0} вид звіту {1} уже є в матриці").format(
                    enums.label("tax_system", self.tax_system), self.report_kind
                ),
                frappe.ValidationError,
            )
