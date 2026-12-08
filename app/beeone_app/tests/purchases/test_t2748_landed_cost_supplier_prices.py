# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2748 (F-364): «Додаткові витрати» (Landed Cost) register the supplier prices of the allocated receipt rows with the
allocated costs, so that the «last purchase» of the pricing includes delivery etc. (1С ТТВ: (СуммаТовара + Сумма + НДС) /
Количество). Pure builder tests: documents are frappe._dict, lookups are stubbed."""

import unittest
from unittest import mock

import frappe

from beeone_app.purchases import purchase_documents_movements as lc
from beeone_app.tests.purchases.test_t2265_receipt_movements import _doc as _receipt
from beeone_app.tests.purchases.test_t2265_receipt_movements import _get_value

D = frappe._dict


def _landed(**kw):
    doc = D(doctype="Landed Cost", name="ДВ-1", organization="ORG", currency="UAH", exchange_rate=1,
        exchange_multiplicity=1, posting_date="2026-06-20", posting_time="12:00:00", document_amount=24,
        costs=[D(amount=20, vat_amount=4, total=24)],
        allocation=[D(receipt="ПН-1", receipt_row=1, item="STOCK1", qty=2, allocated_amount=24)])
    doc.update(kw)
    return doc


class TestLandedCostSupplierPrices(unittest.TestCase):
    def prices(self, doc, receipt, type_includes_vat=0):
        def value(doctype, name=None, field=None, *args, **kwargs):
            if doctype == "Counterparty Price Type":
                return ("UAH", type_includes_vat)
            if doctype == "VAT Rate":
                return 20
            return _get_value(doctype, name, field)

        with mock.patch.object(frappe.db, "get_value", side_effect=value), mock.patch.object(
            frappe, "get_doc", return_value=receipt
        ), mock.patch(
            "beeone_app.sales.doctype.customer_order.pricing._currency_rate", return_value=(lc.Decimal(1), lc.Decimal(1))
        ):
            return lc.landed_supplier_prices(doc)

    def test_the_price_of_the_receipt_row_plus_the_costs_per_unit(self):
        receipt = _receipt(register_supplier_prices=1, counterparty_price_type="PT")
        rows = self.prices(_landed(), receipt)
        # 50 without VAT + 20 of costs without VAT / 2 units
        self.assertEqual([(r["item"], r["price"], r["counterparty_price_type"]) for r in rows], [("STOCK1", 60.0, "PT")])
        self.assertEqual(str(rows[0]["period"]), "2026-06-20 12:00:00")

    def test_a_price_type_with_vat_takes_the_costs_with_vat(self):
        receipt = _receipt(register_supplier_prices=1, counterparty_price_type="PT")
        # 50 × 1,2 + 24 / 2
        self.assertEqual(self.prices(_landed(), receipt, type_includes_vat=1)[0]["price"], 72.0)

    def test_a_receipt_without_the_option_or_a_row_out_of_range_registers_nothing(self):
        self.assertEqual(self.prices(_landed(), _receipt(counterparty_price_type="PT")), [])
        receipt = _receipt(register_supplier_prices=1, counterparty_price_type="PT")
        allocation = [D(receipt="ПН-1", receipt_row=5, allocated_amount=24)]
        self.assertEqual(self.prices(_landed(allocation=allocation), receipt), [])

    def test_the_register_is_declared_for_landed_cost(self):
        self.assertIn("Counterparty Item Price", lc.LANDED_COST_REGISTERS)
