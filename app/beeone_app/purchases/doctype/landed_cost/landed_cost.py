# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Landed Cost document (ZAK-008): structure and numbering.

Totals, allocation (A13), checks, posting and register movements are added by later tasks.
"""

import frappe
from frappe import _

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ДВ"


class LandedCost(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from beeone_app.purchases.doctype.landed_cost import landed_cost_form

        landed_cost_form.prepare(self)

    def _check_before_post(self):
        self.check_allocation()
        super()._check_before_post()

    def check_allocation(self):
        """додаткові-витрати.md «Перевірки»: the receipts are posted and not later than the document; Σ of the
        allocation = the amount of the costs (T-2549)."""
        from frappe.utils import flt, getdate

        if frappe.flags.get("in_migration_utp"):
            return  # the history of 1С is posted as it was
        for row in self.get("allocation") or []:
            if not row.get("receipt"):
                continue
            status, date = frappe.db.get_value("Purchase Receipt", row.receipt, ["docstatus", "posting_date"]) or (None, None)
            if status != 1:
                frappe.throw(_("Накладну „{0}“ не проведено").format(row.receipt))
            if date and getdate(self.posting_date) < getdate(date):
                frappe.throw(_("Дата раніше за накладну „{0}“").format(row.receipt))
        allocated = flt(sum(flt(r.get("allocated_amount")) for r in self.get("allocation") or []), 2)
        needed = flt(self.get("document_amount"), 2)
        if self.get("allocation") and abs(allocated - needed) > 0.005:
            frappe.throw(_("Розподілено {0}, потрібно {1}").format(allocated, needed))

    def make_movements(self):
        from beeone_app.purchases.purchase_documents_movements import landed_cost_movements

        from beeone_app.finance.management_documents import with_management

        return with_management(self, landed_cost_movements(self))
