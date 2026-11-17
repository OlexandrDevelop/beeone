# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Tax Kind» (BUH-007)."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog


class TaxKind(HiveFirmCatalog):
    """DocType Tax Kind — довідник видів податків і зборів."""

    def validate(self):
        super().validate()
        self.validate_unique_tax_name()
        self.validate_predefined_account()

    def validate_unique_tax_name(self):
        if not self.get("tax_name"):
            return
        existing = frappe.db.get_value(
            "Tax Kind", {"tax_name": self.tax_name, "name": ("!=", self.name)}, "name"
        )
        if existing:
            frappe.throw(
                _("Tax Kind with name {0} already exists: {1}").format(self.tax_name, existing),
                frappe.DuplicateEntryError,
            )

    def validate_predefined_account(self):
        if self.is_new() or not self.get("is_predefined"):
            return
        old = frappe.db.get_value("Tax Kind", self.name, "account")
        if old and old != self.account:
            frappe.throw(_("Cannot change account of predefined Tax Kind"), frappe.ValidationError)
