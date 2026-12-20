# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ВН-1…8, ВН-К1 (видаткова накладна), АВР-1…3 (акт), ПП-1…4 (повернення від покупця) —
posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («продажі»).
"""

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestSalesShipmentPostings(PostingCase):
    def _doc(self, kind="sale", organization=None, **values):
        data = {
            "operation_kind": kind,
            "counterparty": self.customer,
            "contract": self.customer_contract,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "warehouse": self.warehouse,
            "inventory": [{"item": self.item, "stock_owner": "own", "qty": 5, "amount": 1500, "vat_amount": 300, "total": 1800}],
        }
        data.update(values)
        return make_doc("Sales Shipment", organization or self.payer, **data)

    def _stock(self, amount=-500, qty=-5):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": qty, "amount": amount}]}

    def test_vn_1_revenue_vn_3_vat_vn_4_cost(self):
        result = by_code(entries(self._doc(), self._stock()))
        vn1 = result["ВН-1"]
        self.assertEntry(vn1, "361", "702", 1800, dr__counterparty=self.customer, dr__contract=self.customer_contract)
        self.assertEqual(vn1["subconto_dr"]["settlement_document"], ("Sales Shipment", "SAL-T2267-1"))
        # T-2717: як у 1С — ПДВ першої події (оплат угоди немає) на 6432 «непідтверджені»
        self.assertEntry(result["ВН-3"], "702", "6432", 300, cr__counterparty=self.customer)
        vn4 = result["ВН-4"]
        self.assertEntry(vn4, "902", "281", 500, cr__item=self.item, cr__warehouse=self.warehouse)
        self.assertEqual(vn4["qty_cr"], 5)
        self.assertEqual(sorted(result), ["ВН-1", "ВН-3", "ВН-4"])

    def test_vn_4b_cost_by_ledger_batches(self):
        """T-2719: з політикою «Собівартість у бухобліку — партіями при проведенні» — ВН-4Б за партіями, без ВН-4."""
        from unittest import mock

        from beeone_app.ledger import stock_batches
        from beeone_app.ledger.postings import sales_shipment_cost

        with mock.patch.object(sales_shipment_cost, "ledger_cost_on_posting", return_value=True), \
                mock.patch.object(stock_batches, "costs", return_value={1: 420}) as costs:
            result = by_code(entries(self._doc(inventory=[{"item": self.item, "stock_owner": "own", "qty": 5, "conversion_factor": 2,
                "amount": 1500, "vat_amount": 300, "total": 1800, "idx": 1}]), self._stock()))
        self.assertNotIn("ВН-4", result)
        self.assertEntry(result["ВН-4Б"], "902", "281", 420, cr__item=self.item, cr__warehouse=self.warehouse)
        self.assertEqual(result["ВН-4Б"]["qty_cr"], 10)
        self.assertEqual(costs.call_args.args[2][0][1:], (self.item, 10))

    def test_vn_3_not_for_a_non_payer(self):
        doc = self._doc(organization=self.non_payer, contract=self.contract(self.non_payer, self.customer, "with_customer"))
        self.assertNotIn("ВН-3", by_code(entries(doc)))

    def test_vn_2_advance_offset(self):
        movement = {
            "settlement_type": "advance",
            "direction": "expense",
            "amount": -400,
            "amount_currency": -400,
            "contract": self.customer_contract,
            "counterparty": self.customer,
            "settlement_document_type": "Bank Receipt",
            "settlement_document": "НР-T2267-1",
        }
        # T-2717: як у 1С УТП аванс покупця — на 361, як і борг: залік авансу проводки не дає
        self.assertNotIn("ВН-2", by_code(entries(self._doc(inventory=[]), {"Customer Settlements": [movement]})))

    def test_vn_k1_consigned_goods_replace_vn_1_vn_3_vn_4(self):
        consignor_contract = self.contract(self.payer, self.supplier)
        doc = self._doc(inventory=[{"item": self.item, "stock_owner": "consigned", "qty": 1, "total": 600, "vat_amount": 100, "consignor_contract": consignor_contract}])
        # the goods of the consignor do not leave the register «Запаси» of the organization: no ВН-4
        result = entries(doc)
        # T-3027 (ПКУ ст. 189.4): the payer charges the VAT on the whole sale too (ВН-К2: Дт 685 Кт 6432)
        self.assertEqual(codes(result), ["ВН-К1", "ВН-К2"])
        self.assertEntry(result[0], "361", "685", 600, cr__counterparty=self.supplier, cr__contract=consignor_contract)
        self.assertEntry(result[1], "685", "6432", 100, dr__counterparty=self.supplier, cr__counterparty=self.customer)

    def test_vn_5_transfer_to_a_commission_agent(self):
        entry = by_code(entries(self._doc("commission_transfer", inventory=[]), self._stock()))["ВН-5"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("281", 500))
        self.assertEqual(entry["subconto_dr"]["item"], self.item)
        self.assertEqual(entry["subconto_dr"]["counterparty"], self.customer)
        self.assertEqual((entry["qty_dr"], entry["qty_cr"]), (5, 5))

    def test_vn_6_transfer_to_processing(self):
        entry = by_code(entries(self._doc("processing_transfer", inventory=[], processor_warehouse=self.warehouse), self._stock()))["ВН-6"]
        self.assertEntry(entry, "206", "281", 500, dr__item=self.item, dr__warehouse=self.warehouse)

    def test_vn_7_income_of_an_asset_and_vn_8_vat(self):
        doc = self._doc(inventory=[], assets=[{"asset": "АКТ-1", "total": 2400, "vat_amount": 400}])
        result = by_code(entries(doc))
        self.assertEntry(result["ВН-7"], "361", "712", 2400, dr__counterparty=self.customer)
        self.assertEntry(result["ВН-8"], "712", "643", 400, cr__counterparty=self.customer)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(), self._stock())


class TestServiceActPostings(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.products import make_item

        self.service = make_item(item_type="service", vat_rate=self.vat20).name

    def _doc(self, organization=None, **values):
        data = {
            "counterparty": self.customer,
            "contract": self.customer_contract,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "services": [{"item": self.service, "amount": 1000, "vat_amount": 200, "total": 1200}],
        }
        data.update(values)
        return make_doc("Service Act", organization or self.payer, **data)

    def test_avr_1_revenue_and_avr_3_vat(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["АВР-1"], "361", "703", 1200, dr__counterparty=self.customer, dr__contract=self.customer_contract)
        self.assertEqual(result["АВР-1"]["subconto_dr"]["settlement_document"], ("Service Act", "SER-T2267-1"))
        self.assertEntry(result["АВР-3"], "703", "6432", 200, cr__counterparty=self.customer)

    def test_avr_3_not_for_a_non_payer(self):
        doc = self._doc(self.non_payer, contract=self.contract(self.non_payer, self.customer, "with_customer"))
        self.assertEqual(codes(entries(doc)), ["АВР-1"])

    def test_avr_2_advance_offset(self):
        movement = {
            "settlement_type": "advance",
            "amount": -500,
            "amount_currency": -500,
            "contract": self.customer_contract,
            "counterparty": self.customer,
            "settlement_document_type": "Bank Receipt",
            "settlement_document": "НР-T2267-1",
        }
        # T-2717: аванс на 361, як і борг — заліку немає
        self.assertNotIn("АВР-2", by_code(entries(self._doc(services=[]), {"Customer Settlements": [movement]})))

    def test_avr_4_the_act_posts_no_cost(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -100}]}
        self.assertEqual({e["rule_code"] for e in entries(self._doc(), stock)}, {"АВР-1", "АВР-3"})

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestCustomerReturnPostings(PostingCase):
    def _doc(self, **values):
        data = {
            "operation_kind": "from_customer",
            "counterparty": self.customer,
            "contract": self.customer_contract,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "warehouse": self.warehouse,
            "base_shipment": "ВН-T2267-1",
            "inventory": [{"item": self.item, "qty": 2, "amount": 600, "vat_amount": 120, "total": 720}],
        }
        data.update(values)
        return make_doc("Customer Return", self.payer, **data)

    def _same_month(self, value):
        from unittest import mock

        from beeone_app.ledger.postings import service_act_return

        return mock.patch.object(service_act_return, "_same_month", return_value=value)

    def test_pp_1_pp_3_return_in_the_month_of_the_sale(self):
        with self._same_month(True):
            result = by_code(entries(self._doc()))
        self.assertEntry(result["ПП-1"], "702", "361", 720, cr__counterparty=self.customer)
        self.assertEqual(result["ПП-1"]["subconto_cr"]["settlement_document"], ("Sales Shipment", "ВН-T2267-1"))
        # T-2723: як у 1С — червоне сторно ВН-3 / ВН-4
        self.assertEntry(result["ПП-3"], "702", "643", -120, cr__counterparty=self.customer)
        self.assertNotIn("ПП-2", result)

    def test_pp_2_pp_3_return_in_another_month_is_a_deduction_704(self):
        with self._same_month(False):
            result = by_code(entries(self._doc()))
        self.assertEntry(result["ПП-2"], "704", "361", 720)
        self.assertEntry(result["ПП-3"], "704", "643", -120)
        self.assertNotIn("ПП-1", result)

    def test_pp_4_cost_returns_to_stock(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": 2, "amount": 340}]}
        with self._same_month(True):
            entry = by_code(entries(self._doc(), stock))["ПП-4"]
        self.assertEntry(entry, "902", "281", -340, cr__item=self.item, cr__warehouse=self.warehouse)
        self.assertEqual(entry["qty_cr"], -2)

    def test_reflect_off_no_entries(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": 2, "amount": 340}]}
        self.assertSilent(self._doc(), stock)
