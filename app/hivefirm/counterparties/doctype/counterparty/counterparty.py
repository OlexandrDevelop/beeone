# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty catalog."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog


class Counterparty(HiveFirmCatalog):
    """Hierarchical catalog of counterparties (groups and elements)."""

    def autoname(self):
        if not self.code:
            self.code = self._next_code()
        self.name = self.code

    def validate_higher_perm_levels(self):
        # Runs before validate(), while the submitted value is still present:
        # the base implementation would silently reset it.
        self._check_deletion_mark_permission()
        super().validate_higher_perm_levels()

    def _check_deletion_mark_permission(self):
        """Only roles with permlevel-1 write access may change deletion_mark.

        Frappe silently drops higher-permlevel changes, so the denial is explicit.
        """
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return
        before = 0 if self.is_new() else int(
            frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0
        )
        if int(self.deletion_mark or 0) == before:
            return
        if 1 not in self.meta.get_permlevel_access("write"):
            frappe.throw(
                _("No permission to set the deletion mark of a counterparty"),
                frappe.PermissionError,
            )

    @staticmethod
    def _next_code() -> str:
        # Codes are zero-padded numeric strings of equal length, so the lexical
        # order of the column equals the numeric order.
        existing = frappe.get_all(
            "Counterparty",
            filters={"code": ["is", "set"]},
            fields=["code"],
            order_by="code desc",
            limit_page_length=1,
        )
        last = existing[0].get("code") if existing else None
        return f"{int(last or 0) + 1:011d}"
