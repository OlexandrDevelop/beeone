# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Business Line catalog."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from hivefirm.core.catalog import HiveFirmCatalog


class BusinessLine(HiveFirmCatalog):
    """Business Line — a flat finance catalog."""

    def autoname(self):
        self.name = frappe.model.naming.make_autoname("NL-.#####")
        self.code = self.name[:9]

    def validate(self):
        super().validate()
        if not self.get("title"):
            if frappe:
                frappe.throw(_("Title is required"), title=_("Mandatory Field"))
            raise ValueError("Title is required")
