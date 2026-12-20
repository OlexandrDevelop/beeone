# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ПН-1…7, ДВ-1…3, ПвП-1…3, ЗКт-1…3 — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («закупівлі»).
"""

from decimal import Decimal

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestPurchaseReceiptPostings(PostingCase):
    def _receipt(self, organization=None, **values):
        organization = organization or self.payer
        data = {
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "currency": self.currency,
            "warehouse": self.warehouse,
            "department": self.department,
            "operation_kind": "from_supplier",
            "inventory": [{"item": self.item, "qty": 10, "conversion_factor": 1, "amount": 1000, "vat_amount": 200, "total": 1200}],
        }
        data.update(values)
        return make_doc("Purchase Receipt", organization, **data)

    def test_pn_1_stock_and_pn_3_vat_of_a_payer(self):
        result = by_code(entries(self._receipt()))
        pn1, pn3 = result["ПН-1"], result["ПН-3"]
        self.assertEntry(pn1, "281", "631", 1000, dr__item=self.item, dr__warehouse=self.warehouse, cr__counterparty=self.supplier)
        self.assertEqual(pn1["qty_dr"], 10)
        self.assertEqual(pn1["subconto_cr"]["contract"], self.supplier_contract)
        # T-2717: ПДВ першої події (оплат угоди немає) — 6442 «непідтверджений», як у 1С
        self.assertEntry(pn3, "6442", "631", 200, dr__counterparty=self.supplier)

    def test_pn_1_with_vat_for_a_non_payer_and_no_pn_3(self):
        result = by_code(entries(self._receipt(self.non_payer, contract=self.contract(self.non_payer, self.supplier))))
        self.assertEqual(Decimal(str(result["ПН-1"]["amount"])), Decimal(1200))
        self.assertNotIn("ПН-3", result)

    def test_pn_2_services_of_the_supplier(self):
        item = self._income_expense_item()
        doc = self._receipt(
            inventory=[],
            expenses=[{"income_expense_item": item, "department": self.department, "amount": 500, "vat_amount": 100, "total": 600}],
        )
        pn2 = by_code(entries(doc))["ПН-2"]
        self.assertEqual((pn2["account_cr"], Decimal(str(pn2["amount"]))), ("631", Decimal(500)))
        self.assertTrue(pn2["account_dr"].startswith(("9", "8", "2")))
        self.assertEqual(pn2["subconto_dr"].get("income_expense_item"), item)

    def test_pn_2_expense_account_of_the_row(self):
        """T-2720: «Рахунок витрат» рядка (як «Счет затрат» 1С) замість рахунку статті."""
        item = self._income_expense_item()
        doc = self._receipt(inventory=[], expenses=[{"income_expense_item": item, "department": self.department,
            "expense_account": "93", "amount": 500, "vat_amount": 100, "total": 600}])
        self.assertEntry(by_code(entries(doc))["ПН-2"], "93", "631", 500, dr__income_expense_item=item)

    def test_pn_4_advance_offset(self):
        movement = {
            "settlement_type": "advance",
            "direction": "expense",
            "amount": -300,
            "amount_currency": -300,
            "contract": self.supplier_contract,
            "counterparty": self.supplier,
            "settlement_document_type": "Bank Payment",
            "settlement_document": "СР-T2267-1",
        }
        # T-2717: аванс постачальнику — на 631, як і борг: залік авансу проводки не дає
        self.assertNotIn("ПН-4", by_code(entries(self._receipt(inventory=[]), {"Supplier Settlements": [movement]})))

    def test_pn_5_commission_off_balance(self):
        doc = self._receipt(operation_kind="commission_receipt", inventory=[{"item": self.item, "qty": 2, "amount": 400, "total": 400}])
        result = by_code(entries(doc))
        self.assertEqual(list(result), ["ПН-5"])
        self.assertEntry(result["ПН-5"], "024", None, 400, dr__item=self.item, dr__counterparty=self.supplier)
        self.assertEqual(result["ПН-5"]["qty_dr"], 2)

    def test_pn_6_processing_off_balance(self):
        doc = self._receipt(operation_kind="processing_receipt", inventory=[{"item": self.item, "qty": 3, "amount": 90, "total": 90}])
        result = by_code(entries(doc))
        self.assertEqual(list(result), ["ПН-6"])
        self.assertEntry(result["ПН-6"], "022", None, 90, dr__item=self.item, dr__counterparty=self.supplier)

    def test_pn_7_fixed_asset_investment(self):
        asset = self._asset()
        doc = self._receipt(inventory=[], assets=[{"asset": asset, "amount": 800, "vat_amount": 160, "total": 960}])
        pn7 = by_code(entries(doc))["ПН-7"]
        self.assertEntry(pn7, "152", "631", 800, dr__fixed_asset=asset)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._receipt())

    # the records the cases above look up
    def _income_expense_item(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        return make_income_expense_item().name

    def _asset(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        return make_fixed_asset().name


class TestLandedCostPostings(PostingCase):
    def _doc(self, **values):
        data = {
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "currency": self.currency,
            "vat_amount": 40,
            "allocation": [{"item": self.item, "allocated_amount": 200}],
        }
        data.update(values)
        return make_doc("Landed Cost", self.payer, **data)

    def test_dv_1_cost_to_stock_and_dv_2_vat(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ДВ-1"], "281", "631", 200, dr__item=self.item, cr__counterparty=self.supplier)
        self.assertEntry(result["ДВ-2"], "6442", "631", 40, dr__counterparty=self.supplier)

    def test_dv_3_advance_offset(self):
        movement = {
            "settlement_type": "advance",
            "direction": "expense",
            "amount": -50,
            "amount_currency": -50,
            "contract": self.supplier_contract,
            "counterparty": self.supplier,
        }
        # T-2717: аванс на 631 — заліку немає
        self.assertNotIn("ДВ-3", by_code(entries(self._doc(allocation=[], vat_amount=0), {"Supplier Settlements": [movement]})))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestSupplierReturnPostings(PostingCase):
    def _doc(self, **values):
        data = {
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "currency": self.currency,
            "warehouse": self.warehouse,
            "operation_kind": "to_supplier",
            "inventory": [{"item": self.item, "qty": 4, "conversion_factor": 1, "amount": 480, "vat_amount": 96, "total": 576}],
        }
        data.update(values)
        return make_doc("Supplier Return", self.payer, **data)

    def _stock(self, amount=-400):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -4, "amount": amount}]}

    def test_pvp_1_cost_of_the_return_and_pvp_3_vat(self):
        result = by_code(entries(self._doc(), self._stock()))
        self.assertEntry(result["ПвП-1"], "631", "281", 400, cr__item=self.item, cr__warehouse=self.warehouse, dr__counterparty=self.supplier)
        self.assertEqual(result["ПвП-1"]["qty_cr"], 4)
        self.assertEntry(result["ПвП-3"], "631", "644", 96, cr__counterparty=self.supplier)
        # T-3027: the difference of the price 480 and the cost 400 is written on the posting
        self.assertEntry(result["ПвП-2"], "631", "719", 80)

    def test_pvp_2_k1_posts_the_change_of_the_difference(self):
        from frappe.beeone.registers.record_set import RecordSet  # noqa: F401
        from beeone_app.ledger.postings import PostingContext, rules_for

        doc = self._doc()
        rule = next(r for r in rules_for("Supplier Return", "to_supplier") if r.code == "ПвП-2")
        movement = {"item": self.item, "warehouse": self.warehouse, "qty": -4, "amount": -400}
        # the price of the return 480, the cost 400 (income 80): the final cost 400 -> no change
        self.assertEqual(rule.func(PostingContext(doc, frappe_dict(movement), "register:Stock", {"final_cost": Decimal(400)})), [])
        # the final cost 500: the income 80 becomes the expense 20 — the income is stornoed, the expense is written
        income, expense = rule.func(PostingContext(doc, frappe_dict(movement), "register:Stock", {"final_cost": Decimal(500)}))
        self.assertEqual((income["dr"], income["cr"], income["amount"]), ("631", "719", Decimal("-80.00")))
        self.assertEqual((expense["dr"], expense["cr"], expense["amount"]), ("949", "631", Decimal("20.00")))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(), self._stock())


class TestConsignorReportPostings(PostingCase):
    def setUp(self):
        super().setUp()
        # T-3045: the consignor is a VAT payer by his ITN, only then ЗКт-3 gives the credit
        frappe.db.set_value("Counterparty", self.supplier, "itn", "123456789012")

    def _doc(self):
        return make_doc(
            "Consignor Report",
            self.payer,
            counterparty=self.supplier,
            contract=self.supplier_contract,
            currency=self.currency,
            commission_amount=100,
            vat_amount=20,
            inventory=[{"item": self.item, "qty": 3, "amount": 300, "vat_amount": 20, "total": 300, "row_commission_amount": 100}],
        )

    def test_zkt_1_2_3(self):
        # T-3027: 024 at the acceptance price (250 for the 3 sold at 300); the VAT credit of the consignor 100 × 20 / 300 ... see
        # test_t3027_purchases_accounting for the whole scheme (ПКУ ст. 189.4)
        movement = {"Consignment Stock": [{"item": self.item, "counterparty": self.supplier, "qty": -3, "amount": -250, "direction": "expense"}]}
        result = by_code(entries(self._doc(), movement))
        self.assertEntry(result["ЗКт-1"], None, "024", 250, cr__item=self.item, cr__counterparty=self.supplier)
        self.assertEqual(result["ЗКт-1"]["qty_cr"], 3)
        self.assertEntry(result["ЗКт-3"], "644", "685", 13.33, dr__counterparty=self.supplier, cr__counterparty=self.supplier)
        self.assertEntry(result["ЗКт-2"], "685", "703", 93.33, dr__counterparty=self.supplier, dr__contract=self.supplier_contract)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


def frappe_dict(values):
    import frappe

    return frappe._dict(values)
