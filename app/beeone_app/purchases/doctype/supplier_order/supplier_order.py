# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Supplier Order document (ZAK-007): structure, numbering, checks, totals and register movements.

Source of truth: docs/закупівлі/замовлення-постачальнику.md. The checks are in supplier_order_checks.py, the price
algorithms А1з–А4з in beeone_app/purchases/pricing.py, the behaviour of the fields in supplier_order_form.py, the filling
on the basis of a Customer Order (А5з) in supplier_order_basis.py, the movements in purchase_documents_movements.py.
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.purchases import pricing

DEFAULT_PREFIX = "ЗП"


class SupplierOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        from beeone_app.purchases.doctype.supplier_order import supplier_order_checks as checks

        checks.check_required_columns(self)

    def validate(self):
        from beeone_app.purchases.doctype.supplier_order import supplier_order_checks as checks

        checks.check_state(self)
        checks.run_save_checks(self)
        pricing.renumber(self, ("inventory", "payment_calendar"))
        for row in self.get("inventory") or []:
            pricing.sync_row(self, row)
        pricing.recalc_totals(self)
        checks.check_calendar_rows(self)

    def before_submit(self):
        from beeone_app.purchases.doctype.supplier_order import supplier_order_checks as checks

        checks.run_post_checks(self)

    def before_update_after_submit(self):
        from beeone_app.purchases.doctype.supplier_order import supplier_order_checks as checks

        checks.check_period(self)
        checks.run_post_checks(self)

    def before_cancel(self):
        from beeone_app.purchases.doctype.supplier_order import supplier_order_checks as checks

        checks.check_period(self)
        checks.warn_if_received(self)

    def make_movements(self):
        from beeone_app.purchases.purchase_documents_movements import supplier_order_movements

        return supplier_order_movements(self)
