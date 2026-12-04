# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ЗРП-1…6, ПЧ-1…3, СВВ-1…2 — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («роздріб»).
"""

from unittest import mock

from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings import retail
from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class RetailCase(PostingCase):
    def pos_register(self, **values):
        from beeone_app.tests.factories.pricing import make_price_type
        from beeone_app.tests.factories.retail import make_pos_register

        import frappe

        customer = frappe.get_all("Counterparty", filters={"predefined_id": "retail_customer"}, pluck="name")[0]
        price_type = make_price_type(for_sale=1, amount_includes_vat=1, currency=self.currency).name
        return make_pos_register(organization=self.payer, price_type=price_type, currency=self.currency,
            retail_customer=customer, retail_contract=self.contract(self.payer, customer, "with_customer"), **values
        )

    def setUp(self):
        super().setUp()
        import frappe

        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.money import make_acquiring_terminal
        frappe.db.set_single_value("BeeOne Settings", "use_retail", 1)
        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        self.register = self.pos_register()
        self.box = self.register.cash_box
        self.terminal = make_acquiring_terminal(organization=self.payer)
        self.acquirer = self.terminal.acquirer
        self.row = {"item": self.item, "qty": 2, "conversion_factor": 1, "amount": 100, "vat_amount": 20, "total": 120}


class TestRetailSalesReportPostings(RetailCase):
    def _doc(self, **values):
        data = {
            "currency": self.currency,
            "pos_register": self.register.name,
            "cash_box": self.box,
            "store": self.register.store,
            "counterparty": self.register.retail_customer,
            "inventory": [self.row],
            "card_payments": [],
        }
        data.update(values)
        return make_doc("Retail Sales Report Doc", self.payer, **data)

    def test_zrp_1_cash_revenue_and_zrp_3_vat(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ЗРП-1"], "301", "702", 120, dr__cash_box=("Cash Box", self.box))
        self.assertEntry(result["ЗРП-3"], "702", "643", 20, cr__counterparty=self.register.retail_customer)
        self.assertNotIn("ЗРП-2", result)

    def test_zrp_2_card_revenue_is_split_from_cash(self):
        doc = self._doc(card_payments=[{"acquiring_contract": self.terminal.name, "amount": 90}])
        result = entries(doc)
        card = next(e for e in result if e["rule_code"] == "ЗРП-2")
        cash = next(e for e in result if e["rule_code"] == "ЗРП-1")
        self.assertEntry(card, "333", "702", 90, dr__counterparty=self.acquirer)
        self.assertEntry(cash, "301", "702", 30)

    def test_zrp_3_not_for_a_non_payer(self):
        doc = self._doc()
        doc["organization"] = self.non_payer
        self.assertNotIn("ЗРП-3", by_code(entries(doc)))

    def test_zrp_4_cost_of_retail_sales(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.register.warehouse, "qty": -2, "amount": -70}]}
        entry = by_code(entries(self._doc(), stock))["ЗРП-4"]
        self.assertEqual((entry["account_dr"], entry["account_cr"], entry["amount"]), ("902", "282", 70))
        self.assertEqual(entry["qty_cr"], 2)
        self.assertEqual(entry["subconto_cr"].get("item"), self.item)

    def test_zrp_5_shortage_and_zrp_6_surplus_of_cash(self):
        shortage = by_code(entries(self._doc(cash_difference=-15)))["ЗРП-5"]
        self.assertEntry(shortage, "947", "301", 15, cr__cash_box=("Cash Box", self.box))
        surplus = by_code(entries(self._doc(cash_difference=7)))["ЗРП-6"]
        self.assertEntry(surplus, "301", "719", 7, dr__cash_box=("Cash Box", self.box))
        self.assertNotIn("ЗРП-5", by_code(entries(self._doc(cash_difference=7))))
        self.assertNotIn("ЗРП-6", by_code(entries(self._doc())))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(cash_difference=-15, card_payments=[{"acquiring_contract": self.terminal.name, "amount": 50}]))


class TestPosReturnPostings(RetailCase):
    def _doc(self, **values):
        data = {
            "currency": self.currency,
            "pos_register": self.register.name,
            "counterparty": self.register.retail_customer,
            "inventory": [self.row],
            "payments": [{"payment_kind": "cash", "amount": 120}],
        }
        data.update(values)
        return make_doc("POS Return", self.payer, **data)

    def test_pch_1_pch_2_return_in_the_month_of_the_sale(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ПЧ-1"], "702", "301", 120, cr__cash_box=("Cash Box", self.box))
        self.assertEntry(result["ПЧ-2"], "643", "702", 20, dr__counterparty=self.register.retail_customer)

    def test_pch_1_card_return_goes_to_the_acquirer(self):
        register = self.pos_register(acquiring_contract=self.terminal.name)
        doc = self._doc(pos_register=register.name, payments=[{"payment_kind": "card", "amount": 120}])
        self.assertEntry(by_code(entries(doc))["ПЧ-1"], "702", "333", 120, cr__counterparty=self.acquirer)

    def test_pch_in_another_month_is_a_deduction_704(self):
        with mock.patch.object(retail, "_same_month", return_value=False):
            result = by_code(entries(self._doc()))
        self.assertEqual((result["ПЧ-1"]["account_dr"], result["ПЧ-1"]["account_cr"]), ("704", "301"))
        self.assertEqual((result["ПЧ-2"]["account_dr"], result["ПЧ-2"]["account_cr"]), ("643", "704"))

    def test_pch_3_cost_returns_to_stock(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.register.warehouse, "qty": 2, "amount": 70}]}
        entry = by_code(entries(self._doc(), stock))["ПЧ-3"]
        self.assertEqual((entry["account_dr"], entry["account_cr"], entry["amount"]), ("282", "902", 70))
        self.assertEqual(entry["qty_dr"], 2)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestPosCashMovementPostings(RetailCase):
    def _doc(self, kind):
        from beeone_app.tests.factories.company import make_cash_box

        self.organization_box = make_cash_box(organization=self.payer).name
        return make_doc(
            "POS Cash Movement",
            self.payer,
            operation_kind=kind,
            currency=self.currency,
            pos_register=self.register.name,
            cash_box=self.organization_box,
            amount=500,
        )

    def test_svv_1_service_deposit(self):
        entry = by_code(entries(self._doc("service_in")))["СВВ-1"]
        self.assertEntry(entry, "301", "301", 500, dr__cash_box=("Cash Box", self.box), cr__cash_box=("Cash Box", self.organization_box))

    def test_svv_2_service_withdrawal(self):
        entry = by_code(entries(self._doc("service_out")))["СВВ-2"]
        self.assertEntry(entry, "301", "301", 500, dr__cash_box=("Cash Box", self.organization_box), cr__cash_box=("Cash Box", self.box))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("service_in"))
        self.assertSilent(self._doc("service_out"))
