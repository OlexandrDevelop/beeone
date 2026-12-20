# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3020: the automated retail sales report — cost of sales (ЗРП-7) and the returns of the shift posted once.

П(С)БО 15 п. 7, 9 (return reduces the income), П(С)БО 9 п. 22 (cost of the goods sold), Інструкція №291 (902 / 282), ПКУ 187.1.
"""

from unittest import mock

import frappe

from beeone_app.ledger.postings import retail
from beeone_app.retail import retail_report_service as service
from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc
from beeone_app.tests.ledger.test_t2267_posting_retail import RetailCase

SALE = {"qty": 10, "uom": "pcs", "conversion_factor": 1, "price": 120, "amount": 1000, "vat_amount": 200, "total": 1200}
BACK = {"qty": 1, "uom": "pcs", "conversion_factor": 1, "price": 120, "amount": 100, "vat_amount": 20, "total": 120}


class TestAutomatedReport(RetailCase):
    def _report(self, rows, **values):
        data = {
            "operation_kind": "automated", "shift": "SHIFT-T3020", "currency": self.currency,
            "pos_register": self.register.name, "cash_box": self.box, "counterparty": self.register.retail_customer,
            "inventory": [{**self.row, **row} for row in rows], "card_payments": [],
        }
        data.update(values)
        return make_doc("Retail Sales Report Doc", self.payer, **data)

    def _stock(self, **row):
        return {"item": self.item, "warehouse": self.register.warehouse, "qty": -10, "amount": -1000, "line_no": 1, **row}

    def _entries(self, doc, rows):
        with mock.patch.object(retail, "_receipt_stock_rows", return_value=rows):
            return entries(doc)

    def test_cost_of_sales_comes_from_the_receipts_of_the_shift(self):
        result = by_code(self._entries(self._report([{"item": self.item, **SALE}]), [self._stock()]))
        entry = result["ЗРП-7"]
        self.assertEqual((entry["account_dr"], entry["account_cr"], entry["amount"]), ("902", "282", 1000))
        self.assertEqual(entry["qty_cr"], 10)
        self.assertEqual(result["ЗРП-1"]["amount"], 1200)
        self.assertNotIn("ЗРП-4", result)

    def test_manual_report_keeps_zrp_4_and_has_no_zrp_7(self):
        doc = self._report([SALE], operation_kind="non_automated")
        with mock.patch.object(retail, "_receipt_stock_rows", return_value=[self._stock()]):
            result = by_code(entries(doc, {"Stock": [self._stock(amount=-70, qty=-2)]}))
        self.assertEqual(result["ЗРП-4"]["amount"], 70)
        self.assertNotIn("ЗРП-7", result)

    def test_a_return_in_the_shift_reduces_income_cash_and_vat_once(self):
        item = {"item": self.item}
        receipts = [frappe._dict(doctype="POS Receipt", inventory=[frappe._dict({**item, **SALE})], payments=[])]
        folded = service._rows(receipts)
        self.assertEqual((folded[0]["qty"], folded[0]["total"], folded[0]["vat_amount"]), (10, 1200, 200))
        report = self._report([{"item": self.item, **SALE}])
        back = make_doc(
            "POS Return", self.payer, currency=self.currency, pos_register=self.register.name,
            counterparty=self.register.retail_customer, inventory=[{**self.row, "item": self.item, **BACK}],
            payments=[{"payment_kind": "cash", "amount": 120}],
        )
        net = {}
        for entry in self._entries(report, [self._stock()]) + entries(back, {"Stock": [self._stock(qty=1, amount=100)]}):
            for account, sign in ((entry["account_dr"], 1), (entry["account_cr"], -1)):
                net[account] = net.get(account, 0) + sign * float(entry["amount"])
        self.assertEqual(net["301"], 1080)   # 1200 − 120 in cash
        self.assertEqual(net["702"], -900)   # revenue without VAT: 1000 − 100
        self.assertEqual(net["643"], -180)   # VAT 200 − 20
        self.assertEqual(net["902"], 900)    # cost 1000 − returned 100
        self.assertEqual(net["282"], -900)


class TestK1ReceiptCost(TestAutomatedReport):
    """Average cost: the receipt keeps cost 0, К1 carries the final cost 1000 into ЗРП-7 of the automated report."""

    def _movement(self):
        return frappe._dict(
            registrar_type="POS Receipt", registrar="RCPT-1", qty=-10, amount=0, line_no=1, item=self.item,
            item_variant=None, batch=None, warehouse=self.register.warehouse, posting_time="10:00:00",
        )

    def test_k1_posts_the_adjustment_through_zrp_7(self):
        from decimal import Decimal

        from beeone_app.ledger.closing import step_k1
        from beeone_app.tests.ledger.t2267_harness import ledger_on

        report = self._report([{"item": self.item, **SALE}])
        with ledger_on():
            result = step_k1._document_entries(report, self._movement(), Decimal(1000), Decimal(1000))
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]["account_dr"], result[0]["account_cr"], result[0]["amount"], result[0]["rule_code"]), ("902", "282", Decimal(1000), "К1"))

    def test_build_entries_maps_a_receipt_to_the_report_of_its_shift(self):
        from decimal import Decimal

        from beeone_app.ledger.closing import step_k1
        from beeone_app.tests.ledger.t2267_harness import ledger_on

        report = self._report([{"item": self.item, **SALE}])
        adjustment = frappe._dict(amount=-1000, item=self.item, warehouse=self.register.warehouse)
        with ledger_on(), mock.patch.object(step_k1, "_adjustments", return_value=[adjustment]), mock.patch.object(
            step_k1, "_source_movement", return_value=self._movement()
        ), mock.patch.object(step_k1, "_retail_report_of_receipt", return_value=report):
            result, messages = step_k1.build_entries(frappe._dict())
        self.assertEqual(messages, [])
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in result], [("902", "282", Decimal(1000))])
        with mock.patch.object(step_k1, "_adjustments", return_value=[adjustment]), mock.patch.object(
            step_k1, "_source_movement", return_value=self._movement()
        ), mock.patch.object(step_k1, "_retail_report_of_receipt", return_value=None):
            result, messages = step_k1.build_entries(frappe._dict())
        self.assertEqual((result, len(messages)), ([], 1))
