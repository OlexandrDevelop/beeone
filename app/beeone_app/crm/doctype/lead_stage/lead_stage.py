# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Lead Stage» (CRM-002)."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog


class LeadStage(HiveFirmCatalog):
    """DocType Lead Stage — етапи воронки продажів."""

    def autoname(self):
        if self.title:
            self.name = self.title

    def validate(self):
        super().validate()
        self.validate_mandatory_fields()
        self.validate_probability()

    def validate_mandatory_fields(self):
        if not self.get("title"):
            if frappe:
                frappe.throw(_("Title is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Title is required")

        if self.get("sort_order") is None or self.get("sort_order") == "":
            if frappe:
                frappe.throw(_("Sort Order is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Sort Order is required")

    def validate_probability(self):
        if self.stage_kind == "won":
            self.probability = 100.0
        elif self.stage_kind == "lost":
            self.probability = 0.0
        elif self.probability is not None:
            if self.probability < 0 or self.probability > 100:
                if frappe:
                    frappe.throw(_("Імовірність має бути в межах 0–100"), title=_("Lead Stage"))
                else:
                    raise ValueError("Імовірність має бути в межах 0–100")
