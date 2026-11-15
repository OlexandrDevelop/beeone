# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Earning Deduction Kind catalog (ZAR-030)."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog


class EarningDeductionKind(HiveFirmCatalog):
    """Catalog of earnings, deductions and employer contributions."""

    def _set_defaults(self):
        # The class has a form default (accrual), but a record saved through the
        # API must still state it explicitly: remember whether it was supplied
        # before Frappe merges the defaults in.
        self._class_supplied = bool(self.get("earning_class"))
        super()._set_defaults()

    def validate(self):
        self._validate_class_supplied()
        super().validate()

    def _validate_class_supplied(self):
        if not self.is_new() or getattr(self, "_class_supplied", True):
            return
        frappe.throw(
            _("Value missing for: {0}").format(_(self.meta.get_label("earning_class"))),
            frappe.MandatoryError,
        )
