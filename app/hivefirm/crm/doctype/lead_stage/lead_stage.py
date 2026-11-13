# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Lead Stage» (CRM-002)."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from hivefirm.core.catalog import HiveFirmCatalog


class LeadStage(HiveFirmCatalog):
    """DocType Lead Stage — етапи воронки продажів."""

    def validate(self):
        super().validate()
        self.validate_mandatory_fields()

    def validate_mandatory_fields(self):
        if not self.get("title"):
            if frappe:
                frappe.throw(_("Title is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Title is required")

        if self.get("stage_order") is None or self.get("stage_order") == "":
            if frappe:
                frappe.throw(_("Stage Order is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Stage Order is required")
