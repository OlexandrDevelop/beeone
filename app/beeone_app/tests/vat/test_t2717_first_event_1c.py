# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2717 (docs/пдв/перша-подія-1С.md): перша подія з ПДВ як у 1С — залишок угоди (договір; замовлення — лише в договорі
«за замовленнями») на момент документа: оплата — перша подія понад неоплачене відвантаження, відвантаження — понад
попередні оплати."""

import unittest
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.vat import first_event_1c as fe


def doc(doctype, **values):
	d = frappe._dict(doctype=doctype, name="Д-1", organization="Орг", posting_date="2026-11-10", posting_time="10:00:00",
		flags=frappe._dict(), **values)
	d.get = lambda key, default=None: d[key] if key in d else default
	return d


class TestFirstEvent1C(unittest.TestCase):
	def patch(self, name, **kw):
		patcher = mock.patch.object(fe, name, **kw)
		self.addCleanup(patcher.stop)
		return patcher.start()

	def test_deal_by_orders_only(self):
		get_value = self.patch("frappe")
		get_value.db.get_value.return_value = 1
		self.assertEqual(fe.deal("Д", "З-1"), "З-1")
		self.assertEqual(fe.deal("Д", None), "")
		get_value.db.get_value.return_value = 0
		self.assertIsNone(fe.deal("Д", "З-1"))

	def test_order_condition(self):
		values = {}
		self.assertEqual(fe._order_condition("customer_order", None, values), "1 = 1")
		self.assertEqual(fe._order_condition("customer_order", "", values), "(`customer_order` is null or `customer_order` = '')")
		self.assertEqual(fe._order_condition("customer_order", "З-1", values), "`customer_order` = %(order)s")
		self.assertEqual(values["order"], "З-1")
		self.assertEqual(fe._order_condition(None, "З-1", {}), "1 = 0")

	def test_shipment_partly_prepaid(self):
		self.patch("deal", return_value=None)
		balance = self.patch("balance", return_value=Decimal(-4800))  # оплачено 4 800 наперед
		ship = doc("Sales Shipment", contract="Д", customer_order="З-1", document_amount=12000, vat_amount=2000)
		self.assertEqual(fe.event_first_vat(ship), Decimal("1200.00"))
		self.assertEqual(balance.call_args.kwargs["exclude"], ("Sales Shipment", "Д-1"))
		self.assertTrue(balance.call_args.kwargs["payments_inclusive"])

	def test_shipment_fully_prepaid_and_unpaid(self):
		self.patch("deal", return_value=None)
		ship = doc("Sales Shipment", contract="Д", document_amount=12000, vat_amount=2000)
		self.patch("balance", return_value=Decimal(-20000))
		self.assertEqual(fe.event_first_vat(ship), Decimal("0.00"))
		self.patch("balance", return_value=Decimal(3000))  # борг за угодою — передоплати немає
		self.assertEqual(fe.event_first_vat(ship), Decimal("2000.00"))

	def test_landed_cost_amount_with_vat(self):
		lc = doc("Landed Cost", document_amount=1000, vat_amount=200, amount_includes_vat=0)
		self.assertEqual(fe.event_amount(lc), Decimal(1200))
		lc.amount_includes_vat = 1
		self.assertEqual(fe.event_amount(lc), Decimal(1000))

	def test_payment_covers_debt_then_first_event(self):
		self.patch("deal", return_value=None)
		self.patch("balance", return_value=Decimal(6000))  # неоплачене відвантаження 6 000
		pay = doc("Bank Receipt", operation_kind="customer_payment", payment_details=[
			frappe._dict(contract="Д", payment_amount=12000, vat_amount=2000),
		])
		self.assertEqual(fe.payment_first_vat(pay), Decimal("1000.00"))

	def test_two_rows_of_one_deal_share_the_debt(self):
		self.patch("deal", return_value=None)
		balance = self.patch("balance", return_value=Decimal(6000))
		pay = doc("Bank Payment", operation_kind="supplier_payment", payment_details=[
			frappe._dict(contract="Д", payment_amount=6000, vat_amount=1000),
			frappe._dict(contract="Д", payment_amount=6000, vat_amount=1000),
		])
		self.assertEqual(fe.payment_first_vat(pay), Decimal("1000.00"))
		self.assertEqual(balance.call_count, 1)

	def test_other_operation_is_not_first_event(self):
		pay = doc("Bank Receipt", operation_kind="other_receipt", payment_details=[])
		self.assertEqual(fe.payment_first_vat(pay), Decimal(0))

	def test_row_parts_spread_first_event_in_order(self):
		self.patch("event_first_vat", return_value=Decimal(150))
		ship = doc("Sales Shipment")
		rows = [frappe._dict(idx=1, vat_amount=100), frappe._dict(idx=2, vat_amount=100)]
		parts = fe.row_parts(ship, rows)
		self.assertEqual(parts, {1: (Decimal(100), Decimal(0)), 2: (Decimal(50), Decimal(50))})


if __name__ == "__main__":
	unittest.main()
