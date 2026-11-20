# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Lease Agreement catalog (MAI-014).

Lease agreements where the organization is the lessee (docs/майно/договори-оренди.md).
Structure only: conditional mandatory fields are declared in the DocType
(mandatory_depends_on); checks, the schedule calculation (A1, MAI-016) is in lease_math.py.
"""

import frappe
from frappe import _

from hivefirm.assets import enums
from hivefirm.core.catalog import HiveFirmCatalog

DOCTYPE = "Lease Agreement"


class LeaseAgreement(HiveFirmCatalog):
    def autoname(self):
        self.assign_code()
        self.name = self.code

    def before_insert(self):
        self.assign_code()

    def assign_code(self):
        if self.code:
            return
        top = frappe.db.sql(
            """select max(code) from "tabLease Agreement" where code ~ '^[0-9]+$'"""
        )[0][0]
        self.code = f"{int(top or 0) + 1:08d}"

    def validate(self):
        super().validate()
        if not self.lease_kind:
            self.lease_kind = enums.default("lease_kind")
        if self.lease_kind not in enums.ids("lease_kind"):
            frappe.throw(_("Невідомий вид оренди"))
        self.fill_title()
        self.recalculate_schedule()

    def recalculate_schedule(self):
        """Algorithm A1 (hivefirm.assets.lease_math) for a finance lease."""
        from hivefirm.assets.doctype.lease_agreement.lease_agreement_form import recalculate

        recalculate(self)

    def fill_title(self):
        self.title = (self.title or "").strip()
        if self.title:
            return
        number = frappe.db.get_value("Counterparty Contract", self.contract, "contract_number") if self.contract else ""
        lessor = frappe.db.get_value("Counterparty", self.counterparty, "counterparty_name") if self.counterparty else ""
        parts = [enums.label("lease_kind", self.lease_kind), lessor or self.counterparty, number]
        self.title = " ".join(p for p in parts if p)[:150]
