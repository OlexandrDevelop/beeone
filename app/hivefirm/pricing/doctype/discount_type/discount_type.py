# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Discount Type» (CIN-007)."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from hivefirm.core.catalog import HiveFirmCatalog


class DiscountType(HiveFirmCatalog):
    """DocType Discount Type — довідник видів ручних і автоматичних знижок/націнок."""

    def validate(self):
        super().validate()
        self.validate_mandatory_fields()

    def validate_mandatory_fields(self):
        if not self.get("title"):
            if frappe:
                frappe.throw(_("Title is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Title is required")

        if not self.get("discount_method"):
            if frappe:
                frappe.throw(_("Discount Method is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Discount Method is required")

        if self.get("value") is None or self.get("value") == "":
            if frappe:
                frappe.throw(_("Value is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Value is required")
