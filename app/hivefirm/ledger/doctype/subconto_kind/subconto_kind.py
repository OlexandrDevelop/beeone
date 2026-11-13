# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Subconto Kind» (BUH-001)."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from hivefirm.core.catalog import HiveFirmCatalog


class SubcontoKind(HiveFirmCatalog):
    """DocType Subconto Kind — план видів характеристик субконто бухобліку."""

    def validate(self):
        super().validate()
        self.validate_mandatory_fields()

    def validate_mandatory_fields(self):
        is_dynamic = int(self.get("is_dynamic") or 0)
        if not is_dynamic and not self.get("reference_doctype"):
            if frappe:
                frappe.throw(
                    _("Reference DocType is required when Subconto Kind is not dynamic"),
                    title=_("Mandatory Field"),
                )
            else:
                raise ValueError("Reference DocType is required when Subconto Kind is not dynamic")

        if is_dynamic and not self.get("allowed_doctypes"):
            if frappe:
                frappe.throw(
                    _("Allowed DocTypes is required when Subconto Kind is dynamic"),
                    title=_("Mandatory Field"),
                )
            else:
                raise ValueError("Allowed DocTypes is required when Subconto Kind is dynamic")
