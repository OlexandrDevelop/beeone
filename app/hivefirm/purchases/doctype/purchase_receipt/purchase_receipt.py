# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Purchase Receipt document (ZAK-027): structure, numbering, checks, totals and register movements.

Source of truth: docs/закупівлі/прибуткова-накладна.md. The movements are in purchase_receipt_movements.py, the checks in
purchase_receipt_checks.py, the behaviour of the fields in purchase_receipt_form.py, the filling on the basis of a Supplier
Order (А6з) in purchase_receipt_basis.py, the batches and the serial numbers created on posting in
purchase_receipt_references.py; the algorithms А1з–А3з are shared with the Supplier Order (hivefirm/purchases/pricing.py).
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for
from hivefirm.purchases import pricing

DEFAULT_PREFIX = "ПН"
TABLES = ("inventory", "expenses", "assets")


class PurchaseReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        from hivefirm.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

        checks.check_required_columns(self)

    def validate(self):
        from hivefirm.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

        checks.run_save_checks(self)
        pricing.renumber(self, TABLES)
        for table in TABLES:
            for row in self.get(table) or []:
                pricing.sync_row(self, row)
        # docs: document_amount = Σ total, vat_amount = Σ vat_amount of «Запаси», «Витрати» and «Майно»; the server recounts
        pricing.recalc_totals(self, TABLES)

    def before_submit(self):
        from hivefirm.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks
        from hivefirm.purchases.doctype.purchase_receipt import purchase_receipt_references as references
        from hivefirm.purchases.doctype.purchase_receipt.purchase_receipt_movements import ensure_movement_registers

        checks.run_post_checks(self)
        ensure_movement_registers()
        references.create_references(self)

    def before_update_after_submit(self):
        # editing a posted document in place (П17): the movements are rewritten by the platform
        from hivefirm.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks
        from hivefirm.purchases.doctype.purchase_receipt import purchase_receipt_references as references

        checks.check_period(self)
        checks.run_post_checks(self)
        references.create_references(self)

    def before_cancel(self):
        from hivefirm.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

        checks.check_period(self)

    def make_movements(self):
        from hivefirm.purchases.doctype.purchase_receipt.purchase_receipt_movements import make_movements

        return make_movements(self)

    def check_balances(self):
        """A posted receipt cannot be unposted or lowered when its stock is already used; the registers of the stock are
        checked by the platform controls."""
        from hivefirm.inventory import balances
        from hivefirm.purchases.doctype.purchase_receipt.purchase_receipt_checks import check_not_used

        movements = self._collect_movements()
        prior = self.get_doc_before_save()
        first_posting = self.docstatus == 1 and prior is not None and prior.docstatus == 0
        # a repost is controlled by its new movements (check_stock below), not as an unposting
        if not first_posting and not self.flags.get("reposting"):
            check_not_used(movements)
        balances.check_stock(self, movements)
        balances.check_bin_stock(self, movements)
        balances.check_to_receive(self, movements)
        balances.check_serials(self, movements)
