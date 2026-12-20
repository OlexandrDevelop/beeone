# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3027: purchases — the return to the supplier, the landed cost, the consignor report (audit 2026-12-20).

AC1 a return at a price other than the cost: 631 equals the settlements register without К1 (ПвП-2 on the posting).
AC2 a return under a foreign-currency contract lowers the foreign balance of 632. AC3 the return and the landed cost for a
purchase «ПДВ у вартості» and for a non-payer move nothing on 644. AC4 024 after the sale of all the goods of the consignor
is 0. AC5 the commission agent charges the VAT on the whole sale and gets the credit by the consignor's tax invoice.

Source of truth: docs/закупівлі/повернення-постачальнику.md (А10з), docs/закупівлі/додаткові-витрати.md, docs/закупівлі/звіт-комітенту.md,
docs/продажі/видаткова-накладна.md; П(С)БО 9 п. 8, НП(С)БО 21 п. 8, ПКУ ст. 189.4, 187.1, 198.1, 198.5, Інструкція № 291.
"""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.ledger.postings import PostingContext, purchases, rules_for
from beeone_app.tests.ledger.t2267_harness import entries, make_doc, posting_case_class

PostingCase = posting_case_class()


def of(result, code):
    return [e for e in result if e["rule_code"] == code]


def dr_total(result, account):
    """Σ of the amounts debited to the account by the entries."""
    return sum((Decimal(str(e["amount"])) for e in result if e.get("account_dr") == account), Decimal(0))


def cr_total(result, account):
    return sum((Decimal(str(e["amount"])) for e in result if e.get("account_cr") == account), Decimal(0))


class TestSupplierReturnDifference(PostingCase):
    """Bought 10 @ 100 and 10 @ 120 (the average cost 110); returned 1 piece at 120 + VAT 24."""

    def _doc(self, organization=None, **values):
        data = {
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "currency": self.currency,
            "warehouse": self.warehouse,
            "operation_kind": "to_supplier",
            "inventory": [{"item": self.item, "qty": 1, "conversion_factor": 1, "amount": 120, "vat_amount": 24, "total": 144}],
        }
        data.update(values)
        return make_doc("Supplier Return", organization or self.payer, **data)

    def _stock(self, cost):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -cost}]}

    def test_price_above_cost_is_written_on_the_posting(self):
        result = entries(self._doc(), self._stock(110))
        self.assertEqual([(e["account_dr"], e["account_cr"], Decimal(str(e["amount"]))) for e in result if e["rule_code"] == "ПвП-1"],
                         [("631", "281", Decimal(110))])
        diff = of(result, "ПвП-2")
        self.assertEqual([(e["account_dr"], e["account_cr"], Decimal(str(e["amount"]))) for e in diff], [("631", "719", Decimal(10))])
        self.assertEqual([(e["account_dr"], e["account_cr"], Decimal(str(e["amount"]))) for e in of(result, "ПвП-3")],
                         [("631", "644", Decimal(24))])
        # 631 is debited by the price of the return with VAT, as the settlements register is
        self.assertEqual(dr_total(result, "631"), Decimal(144))

    def test_price_below_cost_is_an_expense(self):
        result = entries(self._doc(), self._stock(130))
        diff = of(result, "ПвП-2")
        self.assertEqual([(e["account_dr"], e["account_cr"], Decimal(str(e["amount"]))) for e in diff], [("949", "631", Decimal(10))])
        # 130 + 24 debited, 10 credited back: the net debit of 631 is the price with VAT
        self.assertEqual(dr_total(result, "631") - cr_total(result, "631"), Decimal(144))

    def test_price_equal_to_cost_has_no_difference(self):
        self.assertEqual(of(entries(self._doc(), self._stock(120)), "ПвП-2"), [])

    def test_rows_of_one_item_take_their_own_price(self):
        # NPS-1: rows A 1@120 and A 1@100 (VAT 24 and 20), the average cost 110 each: Σ Дт 631 = 220 + 44 = the register
        doc = self._doc(inventory=[
            {"item": self.item, "qty": 1, "conversion_factor": 1, "amount": 120, "vat_amount": 24, "total": 144},
            {"item": self.item, "qty": 1, "conversion_factor": 1, "amount": 100, "vat_amount": 20, "total": 120},
        ])
        stock = {"Stock": [
            {"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -110, "line_no": 1},
            {"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -110, "line_no": 2},
        ]}
        result = entries(doc, stock)
        self.assertEqual([Decimal(str(e["amount"])) for e in of(result, "ПвП-2")], [Decimal(10), Decimal(10)])
        self.assertEqual([e["account_dr"] for e in of(result, "ПвП-2")], ["631", "949"])
        self.assertEqual(dr_total(result, "631") - cr_total(result, "631"), Decimal(264))

    def test_difference_goes_to_the_document_of_the_receipt(self):
        # NPS-2: ПвП-1, ПвП-2 and ПвП-3 are on the same ДР — the receipt of the purchase, as the register
        with mock.patch.object(purchases, "_receipt_vat_in_cost", return_value=False):
            result = entries(self._doc(base_receipt="ПН-T3027-9"), self._stock(110))
        for code in ("ПвП-1", "ПвП-2", "ПвП-3"):
            (entry,) = of(result, code)
            self.assertEqual(entry["subconto_dr"].get("settlement_document"), ("Purchase Receipt", "ПН-T3027-9"), code)

    def _k1(self, final_cost, cost=110):
        doc = self._doc()
        rule = next(r for r in rules_for("Supplier Return", "to_supplier") if r.code == "ПвП-2")
        movement = frappe._dict({"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -cost})
        return rule.func(PostingContext(doc, movement, "register:Stock", {"final_cost": Decimal(final_cost)}))

    def test_k1_posts_the_change_of_the_difference(self):
        # the cost grew from 110 to 115: the income 10 becomes 5, ПвП-2 is stornoed by 5 on the same pair
        (entry,) = self._k1(115)
        self.assertEqual((entry["dr"], entry["cr"], entry["amount"]), ("631", "719", Decimal("-5.00")))

    def test_k1_flips_the_difference(self):
        # 110 -> 125: the income 10 is stornoed, the expense 5 is written (631 stays equal to the price)
        first, second = self._k1(125)
        self.assertEqual((first["dr"], first["cr"], first["amount"]), ("631", "719", Decimal("-10.00")))
        self.assertEqual((second["dr"], second["cr"], second["amount"]), ("949", "631", Decimal("5.00")))

    def test_k1_without_a_change_in_the_difference_side(self):
        # the cost fell 110 -> 100: the income grows by 10
        (entry,) = self._k1(100)
        self.assertEqual((entry["dr"], entry["cr"], entry["amount"]), ("631", "719", Decimal("10.00")))

    def test_non_payer_returns_the_price_with_vat_and_has_no_644(self):
        organization = self.non_payer
        doc = self._doc(organization, contract=self.contract(organization, self.supplier))
        result = entries(doc, self._stock(144))
        self.assertEqual(of(result, "ПвП-3"), [])
        self.assertEqual(of(result, "ПвП-2"), [])
        self.assertEqual(dr_total(result, "631"), Decimal(144))
        self.assertEqual(cr_total(result, "644") + dr_total(result, "644"), 0)

    def test_vat_in_cost_purchase_has_no_vat_reversal(self):
        # the receipt was «ПДВ у вартість»: the stock cost 144 with VAT; the return writes only 144 off 631
        result = entries(self._doc(vat_in_cost=1), self._stock(144))
        self.assertEqual(of(result, "ПвП-3"), [])
        self.assertEqual(of(result, "ПвП-2"), [])
        self.assertEqual(dr_total(result, "631"), Decimal(144))
        self.assertEqual(cr_total(result, "644") + dr_total(result, "644"), 0)

    def test_vat_in_cost_follows_the_base_receipt(self):
        with mock.patch.object(purchases, "_receipt_vat_in_cost", return_value=True):
            result = entries(self._doc(base_receipt="ПН-T3027-1"), self._stock(144))
        self.assertEqual(of(result, "ПвП-3"), [])
        self.assertEqual(dr_total(result, "631"), Decimal(144))

    def test_vat_in_cost_price_below_cost_is_an_expense_of_the_difference_only(self):
        # a payer, the VAT in the cost: the cost 150, the price 144: 949 6, not the VAT
        result = entries(self._doc(vat_in_cost=1), self._stock(150))
        diff = of(result, "ПвП-2")
        self.assertEqual([(e["account_dr"], e["account_cr"], Decimal(str(e["amount"]))) for e in diff], [("949", "631", Decimal(6))])


class TestSupplierReturnCurrency(PostingCase):
    """A return under a contract in USD at the rate 40: the foreign balance of 632 falls by the price of the return."""

    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_currency
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        self.usd = make_currency("USD").name
        self.fx_contract = make_counterparty_contract(
            counterparty=self.supplier, organization=self.payer, contract_kind="with_supplier", settlement_currency=self.usd,
            settlement_mode="by_documents",
        ).name

    def _doc(self):
        # 3 pieces at 10 USD + VAT 6 USD = 36 USD = 1440 UAH; the stock cost 1100 UAH
        return make_doc(
            "Supplier Return", self.payer, counterparty=self.supplier, contract=self.fx_contract, currency=self.usd, exchange_rate=40,
            exchange_multiplicity=1, warehouse=self.warehouse, operation_kind="to_supplier",
            inventory=[{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 30, "vat_amount": 6, "total": 36}],
        )

    def _stock(self, cost=1100):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -3, "amount": -cost}]}

    def test_foreign_balance_of_632_falls_by_the_price_of_the_return(self):
        result = entries(self._doc(), self._stock())
        pvp_1, pvp_3 = of(result, "ПвП-1")[0], of(result, "ПвП-3")[0]
        self.assertEqual((pvp_1["account_dr"], Decimal(str(pvp_1["amount"]))), ("632", Decimal(1100)))
        self.assertEqual((pvp_1["currency_dr"], Decimal(str(pvp_1["currency_amount_dr"]))), (self.usd, Decimal(30)))
        self.assertEqual((pvp_3["account_dr"], Decimal(str(pvp_3["amount"]))), ("632", Decimal(240)))
        self.assertEqual(Decimal(str(pvp_3["currency_amount_dr"])), Decimal(6))
        diff = of(result, "ПвП-2")[0]
        # 30 USD = 1200 UAH against the cost 1100: 100 UAH of income, a difference in the accounting currency only
        self.assertEqual((diff["account_dr"], diff["account_cr"], Decimal(str(diff["amount"]))), ("632", "719", Decimal(100)))
        self.assertIsNone(diff.get("currency_dr"))
        # Σ the foreign amount debited to 632 = the return (36 USD), Σ UAH = 1440
        self.assertEqual(sum((Decimal(str(e.get("currency_amount_dr") or 0)) for e in result if e.get("account_dr") == "632"), Decimal(0)), Decimal(36))
        self.assertEqual(dr_total(result, "632"), Decimal(1440))

    def test_k1_changes_the_accounting_currency_only(self):
        rule = next(r for r in rules_for("Supplier Return", "to_supplier") if r.code == "ПвП-1")
        movement = frappe._dict({"item": self.item, "warehouse": self.warehouse, "qty": -3, "amount": -1100})
        entry = rule.func(PostingContext(self._doc(), movement, "register:Stock", {"final_cost": Decimal(1150)}))[0]
        self.assertNotIn("currency_dr", entry)


class TestLandedCostVat(PostingCase):
    """A landed cost of 200 + VAT 40 allocated to one receipt."""

    def _doc(self, organization=None, receipt_in_cost=False, **values):
        data = {
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "currency": self.currency,
            "document_amount": 200,
            "vat_amount": 40,
            "allocation": [{"item": self.item, "allocated_amount": 200, "receipt": "ПН-T3027-1"}],
        }
        data.update(values)
        return make_doc("Landed Cost", organization or self.payer, **data)

    def _run(self, doc, in_cost):
        with mock.patch.object(purchases, "_receipt_vat_in_cost", return_value=in_cost):
            return entries(doc)

    def test_payer_with_credit_is_unchanged(self):
        result = self._run(self._doc(), False)
        self.assertEqual(Decimal(str(of(result, "ДВ-1")[0]["amount"])), Decimal(200))
        self.assertEqual((of(result, "ДВ-2")[0]["account_dr"], Decimal(str(of(result, "ДВ-2")[0]["amount"]))), ("6442", Decimal(40)))

    def test_vat_in_cost_goes_to_the_stock_without_644(self):
        result = self._run(self._doc(), True)
        self.assertEqual([(e["account_dr"], e["account_cr"], Decimal(str(e["amount"]))) for e in of(result, "ДВ-1")], [("281", "631", Decimal(240))])
        self.assertEqual(of(result, "ДВ-2"), [])
        self.assertEqual(dr_total(result, "6442") + dr_total(result, "6441") + dr_total(result, "644"), 0)

    def test_amount_includes_vat_in_cost(self):
        # the document amount 240 includes the VAT 40: the stock takes all 240
        result = self._run(self._doc(document_amount=240, amount_includes_vat=1, allocation=[
            {"item": self.item, "allocated_amount": 240, "receipt": "ПН-T3027-1"}]), True)
        self.assertEqual(Decimal(str(of(result, "ДВ-1")[0]["amount"])), Decimal(240))
        self.assertEqual(of(result, "ДВ-2"), [])

    def test_non_payer_has_no_644(self):
        organization = self.non_payer
        result = self._run(self._doc(organization, contract=self.contract(organization, self.supplier)), False)
        self.assertEqual(Decimal(str(of(result, "ДВ-1")[0]["amount"])), Decimal(240))
        self.assertEqual(of(result, "ДВ-2"), [])

    def test_mixed_receipts_split_the_vat(self):
        # 100 to a receipt with the VAT in the cost, 100 to an ordinary one: VAT 20 in the stock, 20 a credit
        doc = self._doc(allocation=[
            {"idx": 1, "item": self.item, "allocated_amount": 100, "receipt": "ПН-A"},
            {"idx": 2, "item": self.item, "allocated_amount": 100, "receipt": "ПН-B"},
        ])
        with mock.patch.object(purchases, "_receipt_vat_in_cost", side_effect=lambda receipt: receipt == "ПН-A"):
            result = entries(doc)
        self.assertEqual([Decimal(str(e["amount"])) for e in of(result, "ДВ-1")], [Decimal(120), Decimal(100)])
        self.assertEqual(Decimal(str(of(result, "ДВ-2")[0]["amount"])), Decimal(20))
        self.assertEqual(dr_total(result, "631") + dr_total(result, "281"), dr_total(result, "281") + Decimal(0))
        self.assertEqual(sum((Decimal(str(e["amount"])) for e in result if e.get("account_cr") == "631"), Decimal(0)), Decimal(240))


class TestLandedCostKopeck(PostingCase):
    def test_mixed_receipts_sum_to_the_document_total(self):
        # NPS-3: 200 + VAT 40.01, 100 in the cost / 100 a credit: Σ Кт 631 = 240.01
        doc = make_doc("Landed Cost", self.payer, counterparty=self.supplier, contract=self.supplier_contract, currency=self.currency,
                       document_amount=200, vat_amount=Decimal("40.01"), allocation=[
            {"idx": 1, "item": self.item, "allocated_amount": 100, "receipt": "ПН-A"},
            {"idx": 2, "item": self.item, "allocated_amount": 100, "receipt": "ПН-B"}])
        with mock.patch.object(purchases, "_receipt_vat_in_cost", side_effect=lambda receipt: receipt == "ПН-A"):
            result = entries(doc)
        self.assertEqual(cr_total(result, "631"), Decimal("240.01"))
        self.assertEqual([Decimal(str(e["amount"])) for e in of(result, "ДВ-1")], [Decimal("120.01"), Decimal(100)])
        self.assertEqual(Decimal(str(of(result, "ДВ-2")[0]["amount"])), Decimal("20.00"))


class TestConsignorReport(PostingCase):
    """The commission agent sold the consignor's goods for 1200 (VAT 200); the commission is 120, so the consignor's part
    is 1080 with VAT 180 (ПКУ ст. 189.4). The consignor is a payer: his ITN is filled (T-3045)."""

    def setUp(self):
        super().setUp()
        frappe.db.set_value("Counterparty", self.supplier, "itn", "123456789012")

    def _doc(self, organization=None, **values):
        data = {
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "currency": self.currency,
            "commission_amount": 120,
            "vat_amount": 200,
            "document_amount": 1200,
            "inventory": [{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 1000, "vat_amount": 200, "total": 1200,
                           "row_commission_amount": 120}],
        }
        data.update(values)
        return make_doc("Consignor Report", organization or self.payer, **data)

    def _consignment(self, amount=-1000, qty=-3):
        return {"Consignment Stock": [{"item": self.item, "counterparty": self.supplier, "qty": qty, "amount": amount,
                                        "kind": "accepted", "state": "sold", "direction": "expense"}]}

    def test_024_is_written_off_at_the_acceptance_price(self):
        # accepted for 1000, sold for 1200: 024 is credited by 1000, the balance is 0 (not −200)
        result = entries(self._doc(), self._consignment())
        (entry,) = of(result, "ЗКт-1")
        self.assertEqual((entry["account_cr"], Decimal(str(entry["amount"])), entry["qty_cr"]), ("024", Decimal(1000), 3))
        accepted = 1000
        self.assertEqual(accepted - Decimal(str(entry["amount"])), 0)

    def test_the_commission_is_without_the_vat_inside_it(self):
        result = entries(self._doc(), self._consignment())
        # Дт 644 Кт 685: 200 × 1080 / 1200 = 180; the VAT inside the commission 200 − 180 = 20; 703 gets 120 − 20
        (credit,) = of(result, "ЗКт-3")
        self.assertEqual((credit["account_dr"], credit["account_cr"], Decimal(str(credit["amount"]))), ("644", "685", Decimal(180)))
        (commission,) = of(result, "ЗКт-2")
        self.assertEqual((commission["account_dr"], commission["account_cr"], Decimal(str(commission["amount"]))), ("685", "703", Decimal(100)))

    def test_685_equals_the_payable_to_the_consignor(self):
        # the agent: Кт 685 1200 (ВН-К1), Дт 685 200 (ВН-К2), Дт 644 Кт 685 180, Дт 685 Кт 703 100 -> 1080 = payable_amount
        result = entries(self._doc(), self._consignment())
        balance = Decimal(1200) - Decimal(200) + cr_total(result, "685") - dr_total(result, "685")
        self.assertEqual(balance, Decimal(1080))

    def test_non_payer_has_the_whole_commission_and_no_vat(self):
        organization = self.non_payer
        doc = self._doc(organization, contract=self.contract(organization, self.supplier), vat_amount=0, document_amount=1000,
                        inventory=[{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 1000, "vat_amount": 0, "total": 1000,
                                    "row_commission_amount": 100}], commission_amount=100)
        result = entries(doc, self._consignment())
        self.assertEqual(of(result, "ЗКт-3"), [])
        self.assertEqual(Decimal(str(of(result, "ЗКт-2")[0]["amount"])), Decimal(100))


class TestCommissionAgentSale(PostingCase):
    """ВН-К2: the agent charges the VAT on the whole sale of the consignor's goods (ПКУ ст. 189.4)."""

    def setUp(self):
        super().setUp()
        self.consignor = self.supplier
        self.consignor_contract = self.supplier_contract

    def _doc(self, organization=None, **values):
        data = {
            "counterparty": self.customer,
            "contract": self.customer_contract,
            "currency": self.currency,
            "operation_kind": "sale",
            "vat_taxation": "taxable",
            "inventory": [{"idx": 1, "item": self.item, "qty": 3, "conversion_factor": 1, "amount": 1000, "vat_amount": 200,
                           "total": 1200, "stock_owner": "consigned", "consignor_contract": self.consignor_contract}],
        }
        data.update(values)
        return make_doc("Sales Shipment", organization or self.payer, **data)

    def test_vat_on_the_whole_sale(self):
        result = entries(self._doc())
        (revenue,) = of(result, "ВН-К1")
        self.assertEqual((revenue["account_cr"], Decimal(str(revenue["amount"]))), ("685", Decimal(1200)))
        (vat,) = of(result, "ВН-К2")
        self.assertEqual((vat["account_dr"], vat["account_cr"], Decimal(str(vat["amount"]))), ("685", "6432", Decimal(200)))
        self.assertEqual(vat["subconto_dr"].get("counterparty"), self.consignor)
        self.assertEqual(vat["subconto_cr"].get("counterparty"), self.customer)
        self.assertEqual(of(result, "ВН-3"), [])

    def test_non_payer_has_no_vat(self):
        organization = self.non_payer
        doc = self._doc(organization, contract=self.contract(organization, self.customer, "with_customer"))
        self.assertEqual(of(entries(doc), "ВН-К2"), [])

    def test_not_taxable_sale_has_no_vat(self):
        self.assertEqual(of(entries(self._doc(vat_taxation="not_taxable")), "ВН-К2"), [])



class TestConsignorNotVatPayer(PostingCase):
    """T-3045: the consignor is a VAT payer if his ITN is filled (`counterparty_form.is_vat_payer`); a non-payer issues no tax
    invoice — no Дт 644 Кт 685 (ПКУ ст. 198.6, 189.4). The sale is 1200 with VAT 200, the commission 120."""

    ITN = "123456789012"

    def _consignor(self, itn):
        """A consignor created by the test itself (the shared supplier is not changed) and his contract."""
        from beeone_app.tests.factories.counterparties import make_counterparty

        consignor = make_counterparty(is_supplier=1, is_consignor=1, itn=itn).name
        return consignor, self.contract(self.payer, consignor)

    def _entries(self, itn):
        consignor, contract = self._consignor(itn)
        doc = make_doc("Consignor Report", self.payer, counterparty=consignor, contract=contract, currency=self.currency,
                       commission_amount=120, vat_amount=200, document_amount=1200,
                       inventory=[{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 1000, "vat_amount": 200,
                                   "total": 1200, "row_commission_amount": 120}])
        consignment = {"Consignment Stock": [{"item": self.item, "counterparty": consignor, "qty": -3, "amount": -1000,
                                               "kind": "accepted", "state": "sold", "direction": "expense"}]}
        return entries(doc, consignment)

    def _balance_685(self, result):
        # the agent: Кт 685 1200 (ВН-К1), Дт 685 200 (ВН-К2) and the entries of the report
        return Decimal(1200) - Decimal(200) + cr_total(result, "685") - dr_total(result, "685")

    def test_payer_consignor_keeps_the_credit(self):
        result = self._entries(self.ITN)
        (credit,) = of(result, "ЗКт-3")
        self.assertEqual((credit["account_dr"], credit["account_cr"], Decimal(str(credit["amount"]))), ("644", "685", Decimal(180)))
        self.assertEqual(Decimal(str(of(result, "ЗКт-2")[0]["amount"])), Decimal(100))
        self.assertEqual(of(result, "ЗКт-4"), [])
        self.assertEqual(self._balance_685(result), Decimal(1080))

    def test_consignor_without_itn_has_no_644(self):
        result = self._entries("")
        self.assertEqual(of(result, "ЗКт-3"), [])
        self.assertEqual(dr_total(result, "644"), 0)
        (commission,) = of(result, "ЗКт-2")
        self.assertEqual((commission["account_dr"], commission["account_cr"], Decimal(str(commission["amount"]))), ("685", "703", Decimal(120)))

    def test_the_vat_without_a_credit_is_the_expense_of_the_agent(self):
        # Дт 949 Кт 685 200: 685 = 1200 − 200 − 120 + 200 = 1080 = payable_amount (sale − commission)
        result = self._entries(None)
        (expense,) = of(result, "ЗКт-4")
        self.assertEqual((expense["account_dr"], expense["account_cr"], Decimal(str(expense["amount"]))), ("949", "685", Decimal(200)))
        self.assertEqual(self._balance_685(result), Decimal(1080))
