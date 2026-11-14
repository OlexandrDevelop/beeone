# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Mailing Opt Out» (CRM-005)."""

try:
    import frappe
    from frappe import _
    from frappe.model.document import Document
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

    class Document:
        def __init__(self, d=None):
            if isinstance(d, dict):
                for k, v in d.items():
                    setattr(self, k, v)

        def get(self, key, default=None):
            return getattr(self, key, default)


class MailingOptOut(Document):
    """DocType Mailing Opt Out — регістр відмови від розсилок."""

    def validate(self):
        if hasattr(super(), "validate"):
            super().validate()
        self.validate_mandatory_fields()

    def validate_mandatory_fields(self):
        if not self.get("channel_value"):
            if frappe:
                frappe.throw(_("Channel Value is required"), title=_("Mandatory Field"))
            else:
                raise ValueError("Channel Value is required")
