# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for DocType Operation (VYR-003)."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import BeeOneCatalog


class Operation(BeeOneCatalog):
    """DocType Operation — технологічні операції виробництва."""

    def autoname(self):
        if self.title:
            self.name = self.title

    def validate(self):
        super().validate()
        self.validate_mandatory()
        self.validate_rates()

    def validate_mandatory(self):
        if not self.get("title"):
            if frappe:
                frappe.throw(_("Title is required"), title=_("Operation"))
            else:
                raise ValueError("Title is required")

    def validate_rates(self):
        if self.norm_hours is not None and float(self.norm_hours) < 0:
            if frappe:
                frappe.throw(_("Норма часу не може бути від'ємною"), title=_("Operation"))
            else:
                raise ValueError("Норма часу не може бути від'ємною")

        if self.rate is not None and float(self.rate) < 0:
            if frappe:
                frappe.throw(_("Розцінка не може бути від'ємною"), title=_("Operation"))
            else:
                raise ValueError("Розцінка не може бути від'ємною")

    def on_trash(self):
        if frappe:
            from beeone_app.manufacturing.operations import check_operation_unused

            check_operation_unused(self.name)
