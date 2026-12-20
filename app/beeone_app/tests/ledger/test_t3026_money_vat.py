# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3026: (1) оплата карткою — перша подія з ПДВ (ОП-ПДВ-1; ПКУ п. 187.1, 187.7, 201.1, 201.10, 201.11) і гасить відвантаження
угоди; (2) валютна сума рядків грошових документів у сумі дорівнює сумі документа (копійки — в останньому рядку, як у
Bank Payment; П(С)БО 21 п. 8 — валютна сума операції не втрачає копійок)."""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.ledger.postings import common as c
from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, make_real, posting_case_class
from beeone_app.tests.ledger.test_t2267_posting_money import MoneyCase
from beeone_app.vat import first_event_1c as fe

PostingCase = posting_case_class()


class TestCardPaymentFirstEvent(MoneyCase):
	def _card(self, amount=1200, vat=200):
		from beeone_app.tests.factories.money import make_acquiring_terminal

		terminal = make_acquiring_terminal(organization=self.payer)
		return make_doc("Card Payment", self.payer, operation_kind="customer_payment", currency=self.currency,
			acquiring_terminal=terminal.name, cash_flow_item=self.flow, document_amount=amount, counterparty=self.customer,
			posting_date="2026-11-28",
			payment_details=[{"contract": self.customer_contract, "settlement_type": "advance", "payment_amount": amount,
				"vat_amount": vat}])

	def test_prepayment_by_card_is_the_first_event(self):
		"""Передоплата карткою 1 200 (ПДВ 200) 28.11, відвантаження немає: Дт 6431 Кт 6432 200 у дату оплати."""
		doc = self._card()
		with mock.patch.object(fe, "balance", return_value=Decimal(0)):
			result = entries(doc, {"Customer Settlements": [self.movement(1200, "advance")]})
		entry = by_code(result)["ОП-ПДВ-1"]
		self.assertEntry(entry, "6431", "6432", 200, dr__counterparty=self.customer)

	def test_payment_of_a_shipped_debt_is_not_the_first_event(self):
		with mock.patch.object(fe, "balance", return_value=Decimal(1200)):
			result = entries(self._card(), {"Customer Settlements": [self.movement(1200, "debt")]})
		self.assertNotIn("ОП-ПДВ-1", by_code(result))

	def test_card_is_a_payment_of_the_deal(self):
		self.assertIn(("Card Payment", "Card Payment Detail"), fe.SIDES["sale"]["payments"])
		self.assertEqual(fe.SIDE_OF["Card Payment"], "sale")

	def test_shipment_after_card_prepayment_is_not_the_first_event(self):
		"""Відвантаження 05.12 на 1 200 (ПДВ 200) після оплати карткою 1 200: залишок угоди −1 200 → перша подія 0."""
		ship = make_doc("Sales Shipment", self.payer, contract=self.customer_contract, document_amount=1200, vat_amount=200,
			posting_date="2026-12-05")
		ship.flags = {}
		with mock.patch.object(fe, "balance", return_value=Decimal(-1200)) as balance:
			self.assertEqual(fe.event_first_vat(ship), Decimal("0.00"))
		self.assertTrue(balance.call_args.kwargs["payments_inclusive"])

	def test_balance_counts_card_payment_without_reflect_flag(self):
		"""The SQL reads Card Payment (no reflect_in_ledger column) without failing."""
		from beeone_app.vat.first_event_1c import balance

		value = balance("sale", self.payer, self.customer_contract, None, "2026-12-05", "10:00:00",
			events_inclusive=False, payments_inclusive=True)
		self.assertEqual(value, Decimal(0))


class TestCurrencyRest(MoneyCase):
	def _usd(self):
		from beeone_app.tests.factories.company import make_currency

		return make_currency("USD").name

	def test_share_sums_to_the_document_amount(self):
		"""100.00 USD на 3 рівні рядки: 33.33 + 33.33 + 33.34."""
		rows = [{"amount": Decimal(1250), "amount_currency": Decimal("33.33")}] * 3
		doc = make_doc("Cash Receipt", self.payer, document_amount=100, flags=frappe._dict())
		with mock.patch.object(c, "register_rows", return_value=[dict(r) for r in rows]):
			shares = [c.share(doc, Decimal(1250), ("Customer Settlements",), row) for row in [object(), object(), object()]]
		self.assertEqual(shares, [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")])
		self.assertEqual(sum(shares), Decimal("100.00"))

	def test_cash_receipt_three_rows_100_usd(self):
		usd = self._usd()
		movements = [self.movement(1250, "debt", amount_currency=-33.33) for _ in range(3)]
		doc = make_doc("Cash Receipt", self.payer, operation_kind="customer_payment", currency=usd, cash_box=self.box,
			cash_flow_item=self.flow, document_amount=100, counterparty=self.customer, exchange_rate=37.5,
			flags=frappe._dict())
		result = [e for e in entries(doc, {"Customer Settlements": movements}) if e["rule_code"] == "ПКО-1"]
		self.assertEqual(len(result), 3)
		self.assertEqual([e["account_dr"] for e in result], ["302"] * 3)
		self.assertEqual(sum(Decimal(str(e["currency_amount_dr"])) for e in result), Decimal("100.00"))
		self.assertEqual(sum(Decimal(str(e["amount"])) for e in result), Decimal(3750))

	def test_different_rows_remainder_on_the_last(self):
		doc = make_doc("Cash Receipt", self.payer, document_amount=100)
		rows = [{"amount": Decimal(a)} for a in (1000, 1000, 1000)]
		with mock.patch.object(c, "register_rows", return_value=rows):
			self.assertEqual(c.share(doc, Decimal(1000), ("Customer Settlements",)), Decimal("33.33"))

	def test_split_keeps_total(self):
		self.assertEqual(sum(c.split(Decimal(100), [Decimal(1)] * 3)), Decimal(100))
