"""«Коригування вартості партій» (user 2026-11-25, as 1С «Корректировка стоимости товаров») and the creditor card of
«Зустрічні вимоги» (1С «Корректировка долга» between a debtor and a creditor)."""

import frappe

from beeone_app.tests.base import HiveFirmTestCase


class TestStockCostAdjustment(HiveFirmTestCase):
    def _doc(self, *rows):
        return frappe.get_doc({
            "doctype": "Stock Cost Adjustment", "organization": "ORG", "posting_date": "2026-03-15", "posting_time": "10:00:00",
            "items": [dict(receipt_document_type="Purchase Receipt", receipt_document="PR-1", item="ITEM", warehouse="WH",
                           qty=720, **row) for row in rows],
        })

    def test_the_change_of_a_row_is_after_minus_before(self):
        doc = self._doc({"cost_before": 170500, "cost_after": 152712}, {"cost_before": 100, "cost_after": 100})
        doc.validate()
        self.assertEqual([row.delta for row in doc.items], [-17788.0, 0.0])
        self.assertEqual(doc.total_delta, -17788.0)

    def test_the_change_goes_to_stock_with_no_quantity(self):
        doc = self._doc({"cost_before": 170500, "cost_after": 152712})
        doc.validate()
        rows = doc.make_movements()["Stock"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["warehouse"], rows[0]["qty"], rows[0]["amount"]), ("WH", 0, -17788.0))


class TestCounterClaimsCreditor(HiveFirmTestCase):
    def test_the_supplier_side_settles_the_creditor_card(self):
        from beeone_app.settlements.doctype.debt_offset.debt_offset_debts_form import side_party

        doc = {"operation_kind": "counter_claims", "counterparty": "BUYER", "second_counterparty": "SUPPLIER"}
        self.assertEqual(side_party(doc, "customer_debts"), "BUYER")
        self.assertEqual(side_party(doc, "supplier_debts"), "SUPPLIER")
        self.assertEqual(side_party({**doc, "second_counterparty": None}, "supplier_debts"), "BUYER")
        # the second counterparty of «Між організаціями» is the mirror, not the supplier side
        self.assertEqual(side_party({**doc, "operation_kind": "inter_organization"}, "supplier_debts"), "BUYER")
