# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3021: the returnable packaging of a sales shipment is credited from the stock once (ТР-2), not by ВН-4 / ВН-9 / ВН-10 again.

Source of truth: docs/бухоблік/проводки-документів.md (ВН-4, ВН-9, ВН-10, ТР-2), docs/продажі/видаткова-накладна.md;
П(С)БО 9 «Запаси» п. 16 (списання запасів — один раз), Інструкція №291 (рахунок 28 — Кт при відпуску; 902), ст. 188.1 ПКУ.
Example: goods 5 pcs (cost 500) and 10 crates at the deposit of 50 (500): 281/204 is credited by 500 for the crates once.
"""

from unittest import mock

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestPackagingNotInCost(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.ledger import make_ledger_account_mapping
        from beeone_app.tests.factories.products import make_item

        self.crate = make_item(vat_rate=self.vat20).name
        make_ledger_account_mapping(account_purpose="stock", organization=self.payer, object_type="Item", object=self.crate, account="204")
        frappe.local.message_log = []
        patch = mock.patch("beeone_app.ledger.postings.sales_shipment_cost.ledger_cost_on_posting", return_value=False)
        patch.start()
        self.addCleanup(patch.stop)

    def _doc(self, net=1500, vat=300):
        return make_doc(
            "Sales Shipment", self.payer, operation_kind="sale", counterparty=self.customer, contract=self.customer_contract,
            currency=self.currency, exchange_rate=1, exchange_multiplicity=1, warehouse=self.warehouse, vat_taxation="taxable",
            inventory=[{"idx": 1, "item": self.item, "stock_owner": "own", "qty": 5, "amount": net, "vat_rate": self.vat20,
                "vat_amount": vat, "total": net + vat}],
            packaging=[{"item": self.crate, "quantity": 10, "price": 50, "amount": 500}],
        )

    def _stock(self):
        # the register «Запаси»: the goods (row 1) and the packaging (row 1 of the table «Тара») — the same line_no
        return {"Stock": [
            {"item": self.item, "warehouse": self.warehouse, "qty": -5, "amount": -500, "line_no": 1},
            {"item": self.crate, "warehouse": self.warehouse, "qty": -10, "amount": -500, "line_no": 1},
        ]}

    def test_ac1_packaging_is_credited_once_by_tr_2_and_902_has_no_packaging(self):
        result = entries(self._doc(), self._stock())
        self.assertEqual(sorted(codes(result)), ["ВН-1", "ВН-3", "ВН-4", "ТР-2"])
        found = by_code(result)
        self.assertEntry(found["ВН-4"], "902", "281", 500, cr__item=self.item)
        self.assertEqual(found["ВН-4"]["qty_cr"], 5)
        self.assertEntry(found["ТР-2"], "361", "204", 500, cr__item=self.crate)
        self.assertEqual(found["ТР-2"]["qty_cr"], 10)
        # 902 is debited by the goods only (500, not 1000); the crates are credited from the stock by 500 once
        self.assertEqual(sum(e["amount"] for e in result if e["account_dr"] == "902"), 500)
        self.assertEqual(sum(e["amount"] for e in result if e["account_cr"] in ("281", "204") and e["subconto_cr"].get("item") == self.crate), 500)

    def test_ac2_minimum_base_ignores_the_packaging_movement(self):
        # net 800 over the cost of goods 500: no ВН-9; with the crates (500) the cost 1000 > 800 would give a false 949/643
        result = entries(self._doc(net=800, vat=160), self._stock())
        self.assertNotIn("ВН-9", codes(result))
        self.assertNotIn("ВН-10", codes(result))
        self.assertFalse([e for e in result if e["account_dr"] == "949" and e["account_cr"] == "643"])
        self.assertEqual(frappe.local.message_log, [])

    def test_ac2_minimum_base_still_works_for_the_goods(self):
        # net 400 under the cost of goods 500: ВН-9 = 20% of 100 = 20, the crates do not add to the base (not 120)
        result = by_code(entries(self._doc(net=400, vat=80), self._stock()))
        self.assertEntry(result["ВН-9"], "949", "643", 20, cr__counterparty=self.customer)
