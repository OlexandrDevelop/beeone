# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty Contract catalog."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.counterparties.doctype.counterparty_contract.counterparty_contract_form import (
    can_change_credit_limit,
    clear_hidden_fields,
)

MAX_PAYMENT_TERM_DAYS = 999


class CounterpartyContract(HiveFirmCatalog):
    """Flat catalog of contracts owned by a counterparty."""

    def validate_higher_perm_levels(self):
        # Runs before validate(), while the submitted value is still present:
        # the base implementation would silently reset it.
        self._check_deletion_mark_permission()
        super().validate_higher_perm_levels()

    def _check_deletion_mark_permission(self):
        """Only roles with permlevel-1 write access may change deletion_mark."""
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return
        before = 0 if self.is_new() else int(
            frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0
        )
        if int(self.deletion_mark or 0) == before:
            return
        if 1 not in self.meta.get_permlevel_access("write"):
            frappe.throw(
                _("No permission to set the deletion mark of a contract"),
                frappe.PermissionError,
            )

    def _keep_credit_limit(self):
        """Only roles with the right to change the debt limit may change it; others keep the stored value."""
        if self.flags.ignore_permissions or frappe.session.user == "Administrator" or can_change_credit_limit():
            return
        before = 0 if self.is_new() else frappe.db.get_value(self.doctype, self.name, "credit_limit")
        self.credit_limit = before or 0

    def validate(self):
        super().validate()
        self._keep_credit_limit()
        clear_hidden_fields(self)
        days = self.payment_term_days
        if days is not None and not 0 <= int(days) <= MAX_PAYMENT_TERM_DAYS:
            frappe.throw(_("Payment term must be between 0 and {0} days").format(MAX_PAYMENT_TERM_DAYS))
