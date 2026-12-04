# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Accounting Policy: periodic information register by (organization, month) (KOM-013)."""

import frappe
from frappe import _
from frappe.model.document import Document


def on_doctype_update():
    frappe.db.add_unique("Accounting Policy", ("organization", "valid_from"), constraint_name="accounting_policy_org_valid_from_key")


after_doctype_insert = on_doctype_update


class AccountingPolicy(Document):
    def validate(self):
        """Reject a duplicate (organization, valid_from) before the insert so that the PostgreSQL transaction stays usable."""
        from beeone_app.company import policy

        policy.check_organization(self)
        policy.check_valid_from(self)
        policy.check_last_record_free(self)
        policy.check_tax_resources(self)
        policy.check_cost_method(self)
        policy.check_other_resources(self)
        from beeone_app.payroll.calc.special_hours import validate_night_percent

        validate_night_percent(self.get("night_pay_percent"))
        duplicate = frappe.db.get_value(
            self.doctype,
            {"organization": self.organization, "valid_from": self.valid_from, "name": ["!=", self.name or ""]},
            "name",
        )
        if duplicate:
            frappe.throw(
                _("Accounting Policy {0} already exists for this organization and date").format(duplicate),
                frappe.UniqueValidationError,
            )

    def on_update(self):
        from beeone_app.company import policy

        policy.clear_cache()

    def on_trash(self):
        from beeone_app.company import policy

        policy.check_last_record_free(self)

    def after_delete(self):
        from beeone_app.company import policy

        policy.clear_cache()
