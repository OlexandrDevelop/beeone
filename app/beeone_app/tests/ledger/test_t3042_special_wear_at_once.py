# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3042 AC4: малоцінні швидкозношувані предмети (рах. 22), включно зі спецодягом, при передачі в експлуатацію списуються
на витрати одразу; кількісний облік за відповідальними — регістр «Спецодяг в експлуатації» і позабалансовий 029.

Source of truth: П(С)БО 9 п. 25 (вартість МШП списується на витрати при передачі в експлуатацію; оперативний облік за
місцями експлуатації і відповідальними особами), Інструкція № 291 (рах. 22, 23, 91-93, позабалансовий 02);
docs/майно/передача-спецодягу-в-експлуатацію.md, docs/бухоблік/проводки-документів.md (СО-1).
"""

from decimal import Decimal
from types import SimpleNamespace

import frappe

from beeone_app.assets import special_wear
from beeone_app.tests.ledger.t2267_harness import codes, entries, make_doc
from beeone_app.tests.ledger.test_t2267_posting_special_wear import SpecialWearCase


class TestSpecialWearAtOnce(SpecialWearCase):
    def setUp(self):
        super().setUp()
        if not frappe.db.exists("Ledger Account", "029"):
            frappe.get_doc({
                "doctype": "Ledger Account", "code": "029", "account_name": "Малоцінні активи в експлуатації",
                "account_kind": "active", "off_balance": 1, "quantity_accounting": 1,
                "subconto": [{"subconto_kind": "item", "turnover_only": 0}],
            }).insert(ignore_permissions=True)

    def _issue(self, **values):
        return make_doc(
            "Special Wear Issue", self.payer, warehouse=self.warehouse, department=self.department, writeoff_method="at_once",
            recipient_type="employee", employee="EMP-1", income_expense_item=self.expense_item,
            items=[{"idx": 1, "item": self.item, "quantity": 2, "cost": 1000, "expensed": 1000}], **values,
        )

    def test_the_whole_cost_goes_from_22_to_the_expense_at_the_transfer(self):
        result = entries(self._issue())
        self.assertEqual(codes(result), ["СО-1", "СО-1"])
        expense, in_use = result
        self.assertEqual((expense["account_dr"], expense["account_cr"], Decimal(str(expense["amount"]))), ("92", "221", Decimal(1000)))
        self.assertEqual(expense["qty_cr"], 2)
        # the off-balance 029: the quantity kept by the item; nothing is deferred on 39
        self.assertEqual((in_use["account_dr"], Decimal(str(in_use["amount"])), in_use["qty_dr"]), ("029", Decimal(1000), 2))
        self.assertNotIn("39", [e.get("account_dr") or e.get("account_cr") for e in result])

    def test_the_lot_of_the_register_is_kept_by_the_responsible_person_without_the_deferred_cost(self):
        lots = special_wear.issue_movements(self._issue(name="ПЕ-T3042-1"))[special_wear.REGISTER]
        (lot,) = lots
        self.assertEqual((lot["employee"], lot["department"], lot["quantity"], lot["cost"], lot["unexpensed"]), ("EMP-1", None, 2, 1000, 0))

    def test_a_new_document_with_the_deferral_is_refused(self):
        from beeone_app.tests.factories.assets import make_special_wear_issue

        for method in ("half", "even"):
            with self.assertRaisesRegex(frappe.ValidationError, "П\\(С\\)БО 9 п. 25"):
                make_special_wear_issue(writeoff_method=method, useful_life_months=6)

    def test_the_lots_of_the_documents_posted_earlier_keep_their_deferral(self):
        from beeone_app.assets.doctype.special_wear_issue.special_wear_issue import SpecialWearIssue

        doc = SpecialWearIssue({"doctype": "Special Wear Issue", "writeoff_method": "half"})
        doc._doc_before_save = SimpleNamespace(docstatus=1)
        doc.check_writeoff_method()  # no error: the old lot goes through 39 as before (СО-2, СО-3)
        self.assertEqual(special_wear.expensed_for("half", 1000), 500)
