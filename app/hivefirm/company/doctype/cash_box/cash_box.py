# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash Box (Каси) catalog (KOM-007)."""

import frappe
from frappe import _
from hivefirm.company.settings import get_setting, is_enabled
from hivefirm.company.utils import is_used, next_code
from hivefirm.core.catalog import HiveFirmCatalog


class CashBox(HiveFirmCatalog):
    def onload(self):
        self.set_onload("use_multiple_organizations", bool(is_enabled("use_multiple_organizations")))
        self.set_onload("use_multi_currency", bool(is_enabled("use_multi_currency")))
        self.set_onload("use_payroll", bool(is_enabled("use_payroll")))
        # KOM-082 defines utils.has_cash_movements; until then any reference counts
        self.set_onload("has_movements", bool(self.name) and is_used(self.doctype, self.name))

    def before_validate(self):
        """Hidden organization / currency are filled with the only organization / the accounting currency."""
        if not self.organization:
            from hivefirm.company.doctype.cash_box.cash_box_form import single_organization

            self.organization = single_organization()
        if not self.currency:
            self.currency = get_setting("accounting_currency") or None

    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def validate_higher_perm_levels(self):
        """A change of deletion_mark by a user without permlevel 1 write access is a permission error."""
        if (
            not self.flags.ignore_permissions
            and not frappe.flags.in_install
            and frappe.session.user != "Administrator"
            and 1 not in self.get_permlevel_access("write")
        ):
            current = int(self.get("deletion_mark") or 0)
            stored = 0 if self.is_new() else int(frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0)
            if current != stored:
                frappe.throw(_("Not permitted to change Deletion Mark"), frappe.PermissionError)
        super().validate_higher_perm_levels()
