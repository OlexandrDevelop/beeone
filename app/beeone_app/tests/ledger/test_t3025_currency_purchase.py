# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3025 (аудит 2026-12-20): the purchase of currency credits the amount actually bought; no double posting of a sale.

Source of truth: docs/гроші/списання-з-рахунку.md (А6), docs/бухоблік/проводки-документів.md (СР-6, СР-6б, СР-6в, НР-7),
П(С)БО 21 п. 8 (the currency is valued at the rate of the NBU on the date of the operation), Інструкція №291 (рахунки 334, 942, 711).

42 500 UAH paid for 1000 USD at the NBU rate 42,00: Дт 334 Кт 311 42 500; Дт 312 Кт 334 1000 USD = 42 000; Дт 942 Кт 334 500.
"""

from decimal import Decimal

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc
from beeone_app.tests.ledger.test_t2824_fx_loans_leases import DAY, ExchangeCase, _net_334


class TestCurrencyPurchaseActualAmount(ExchangeCase):
    def setUp(self):
        super().setUp()
        # the NBU rate of the day is 42,00 (the base case sets 41)
        frappe.db.set_value("Currency Rate", {"currency": self.usd, "rate_date": DAY}, "rate", 42.0)

    def _payment(self, **values):
        data = {
            "operation_kind": "currency_exchange",
            "currency_deal_kind": "buy",
            "currency": self.currency,
            "bank_account": self.bank,
            "currency_account": self.usd_bank,
            "cash_flow_item": self.flow,
            "document_amount": 42500,
            "payment_purpose": "Купівля валюти",
            "posting_date": DAY,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
        }
        data.update(values)
        doc = frappe.new_doc("Bank Payment")
        doc.update({"organization": self.payer, **data})
        return doc

    def test_received_amount_is_credited_at_nbu_and_the_difference_is_942(self):
        doc = self._payment(received_amount=1000)
        movement = doc.exchange_movement()
        self.assertEqual((movement["amount_currency"], movement["amount"]), (1000, 42000))
        stub = make_doc("Bank Payment", self.payer, **{k: doc.get(k) for k in (
            "operation_kind", "currency", "bank_account", "currency_account", "cash_flow_item", "document_amount", "exchange_rate", "exchange_multiplicity")})
        result = entries(stub, {"Cash Balance": [{**movement, "currency": self.usd}]})
        by = by_code(result)
        self.assertEntry(by["СР-6"], "334", "311", 42500)
        self.assertEntry(by["СР-6б"], "312", "334", 42000)
        self.assertEqual(Decimal(str(by["СР-6б"]["currency_amount_dr"])), 1000)
        self.assertEntry(by["СР-6в"], "942", "334", 500)
        self.assertEqual(_net_334(result), (0, 0))

    def test_cheaper_purchase_gain_to_711(self):
        movement = self._payment(document_amount=41500, received_amount=1000).exchange_movement()
        stub = make_doc("Bank Payment", self.payer, operation_kind="currency_exchange", currency=self.currency, bank_account=self.bank,
                        currency_account=self.usd_bank, cash_flow_item=self.flow, document_amount=41500, exchange_rate=1, exchange_multiplicity=1)
        by = by_code(entries(stub, {"Cash Balance": [{**movement, "currency": self.usd}]}))
        self.assertEntry(by["СР-6в"], "334", "711", 500)

    def test_without_received_amount_the_old_nbu_amount(self):
        movement = self._payment(document_amount=42000).exchange_movement()
        self.assertEqual((movement["amount_currency"], movement["amount"]), (1000, 42000))


class TestNoDoubleSale(ExchangeCase):
    def _payment(self):
        doc = frappe.new_doc("Bank Payment")
        doc.update({
            "organization": self.payer, "operation_kind": "currency_exchange", "currency_deal_kind": "sell",
            "currency": self.usd, "bank_account": self.usd_bank, "currency_account": self.bank, "cash_flow_item": self.flow,
            "document_amount": 100, "posting_date": DAY, "exchange_rate": 41, "exchange_multiplicity": 1,
            "received_amount": 4150, "payment_purpose": "Продаж валюти",
        })
        return doc

    def test_receipt_on_the_basis_is_refused(self):
        from beeone_app.money.doctype.bank_payment import bank_payment

        payment = self._payment()
        payment.insert(ignore_permissions=True)
        with unittest_mock_posted(payment):
            with self.assertRaises(frappe.ValidationError):
                bank_payment.make_bank_receipt(payment.name)

    def test_receipt_of_a_posted_exchange_is_refused_and_the_other_way_round(self):
        from beeone_app.money.doctype.bank_payment.bank_payment import duplicate_exchange_receipt
        from beeone_app.tests.factories.money import make_bank_receipt, make_cash_flow_item

        payment = self._payment()
        receipt = make_bank_receipt(
            kind="currency_sale", organization=self.payer, bank_account=self.bank, currency_account=self.usd_bank,
            currency_amount=100, document_amount=4150, posting_date=DAY, cash_flow_item=make_cash_flow_item(direction="receipt").name,
        )
        self.assertEqual(duplicate_exchange_receipt(payment), None, "a draft receipt is not a posting")
        frappe.db.set_value("Bank Receipt", receipt.name, "docstatus", 1)
        self.assertEqual(duplicate_exchange_receipt(payment), receipt.name)
        with self.assertRaises(frappe.ValidationError):
            payment.check_exchange_receipt_duplicate()
        payment.currency_account = None
        self.assertIsNone(duplicate_exchange_receipt(payment))


    def _posted_sale(self):
        """The posted sale of 100 USD for 4 150 UAH."""
        payment = self._payment()
        payment.insert(ignore_permissions=True)
        frappe.db.set_value("Bank Payment", payment.name, "docstatus", 1)
        return payment

    def _hryvnia_receipt(self):
        """The receipt of 4 150 UAH as the import makes it: the sold account, no amount of the sold currency."""
        return self._receipt_4150()

    def _receipt_4150(self):
        from beeone_app.tests.factories.money import make_bank_receipt, make_cash_flow_item

        return make_bank_receipt(
            kind="currency_sale", organization=self.payer, bank_account=self.bank, currency_account=self.usd_bank, currency_amount=0,
            document_amount=4150, posting_date=DAY, cash_flow_item=make_cash_flow_item(direction="receipt").name,
        )

    def test_manual_receipt_of_4150_uah_for_a_posted_sale_is_refused(self):
        self._posted_sale()
        receipt = self._hryvnia_receipt()
        with self.assertRaises(frappe.ValidationError):
            receipt.submit()
        self.assertEqual(frappe.db.get_value("Bank Receipt", receipt.name, "docstatus"), 0, "no second Дт 311 Кт 334 4 150")

    def test_another_amount_is_not_a_duplicate(self):
        self._posted_sale()
        receipt = self._hryvnia_receipt()
        receipt.document_amount = 4000
        receipt.check_exchange_duplicate()

    def test_statement_line_of_4150_uah_for_a_posted_sale_is_refused(self):
        import json

        from beeone_app.money.bank_exchange.create_documents import create_documents
        from beeone_app.tests.factories.money import make_bank_statement_line, make_cash_flow_item

        self._posted_sale()
        line = make_bank_statement_line(
            bank_account=self.bank, amount=4150, operation_date=DAY, line_state="matched",
            allocation=json.dumps({"operation_kind": "currency_sale", "cash_flow_item": make_cash_flow_item(direction="receipt").name, "currency_account": self.usd_bank}),
        )
        result = create_documents([line.name], auto_post=1)
        self.assertEqual(result["errors"], 1, result)
        self.assertIn("вже проведено списанням", result["error_rows"][0]["message"])
        receipts = frappe.get_all("Bank Receipt", filters={"statement_line": line.name, "docstatus": 1})
        self.assertEqual(receipts, [], "no second receipt and no second Cash Balance receipt")


def unittest_mock_posted(payment):
    from unittest import mock

    return mock.patch("beeone_app.money.doctype.bank_payment.bank_payment._posted", return_value=payment)
