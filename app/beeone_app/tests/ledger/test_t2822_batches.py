# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2822 (docs/бухоблік/партії-запасів-бухобліку.md): партії бухобліку не губляться.

- повернення від покупця (червоне сторно ПП-4) відкриває партію з собівартістю відвантаження, наступний продаж її списує;
- продаж у мінус лишає від'ємну партію; наступне надходження її закриває (ПАР-1) і доводить собівартість продажу (ПАР-2),
  на 281 не лишається суми без кількості;
- К1 не коригує ПП-4 з політикою «партіями при проведенні»; «Відновити послідовність» після надходження заднім числом
  перераховує собівартість пізнішого продажу (К1 запускає її за місяць);
- нульова вартість не губить кількість.
"""

import unittest
from datetime import date
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.ledger import batch_sequence
from beeone_app.ledger import stock_batches as sb
from beeone_app.ledger.closing import step_k1
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.ledger.postings import sales_shipment_cost
from beeone_app.patches import ledger_batch_subconto
from beeone_app.tests.ledger.t2267_harness import by_code, entries, ledger_on, make_doc, posting_case_class

PostingCase = posting_case_class()
PR, SS, CR, SUR, WO = "Purchase Receipt", "Sales Shipment", "Customer Return", "Stock Surplus", "Stock Write-off"
STOCK = "281"


def e(rtype, name, date_, dr, cr, amount, qty_dr=0, qty_cr=0, **extra):
	return frappe._dict(registrar_type=rtype, registrar=name, posting_date=date_, posting_time="10:00:00", account_dr=dr,
		account_cr=cr, amount=amount, qty_dr=qty_dr, qty_cr=qty_cr, on_dr=dr == STOCK, on_cr=cr == STOCK, **extra)


MOMENTS = {(PR, "П-1"): ("2026-01-05", "10:00:00"), (CR, "ПВ-1"): ("2026-02-15", "10:00:00"),
	(PR, "П-2"): ("2026-02-20", "10:00:00")}


class TestLayers(unittest.TestCase):
	"""Черга партій з історії проводок (без бази)."""

	def run_layers(self, history):
		short = []
		with mock.patch.object(sb, "_history", return_value=history), \
				mock.patch.object(sb, "_batch_moment", side_effect=lambda b, cache: MOMENTS.get(b, ("2026-03-01", ""))), \
				mock.patch.object(sb, "subconto_of", return_value={}):
			found = sb.layers("Орг", STOCK, "Т", "2026-03-01", "10:00:00", deficits=short)
		return found, short

	def test_return_opens_a_batch_with_the_cost_of_the_shipment(self):
		found, short = self.run_layers([
			e(PR, "П-1", "2026-01-05", STOCK, "631", 1000, qty_dr=10),
			e(SS, "В-1", "2026-02-10", "902", STOCK, 1000, qty_cr=10),
			# ПП-4: червоне сторно собівартості відвантаження (без субконто «Партії», як історія 1С)
			e(CR, "ПВ-1", "2026-02-15", "902", STOCK, -200, qty_cr=-2),
		])
		self.assertEqual(found, [[(CR, "ПВ-1"), Decimal(2), Decimal(200)]])
		self.assertEqual(short, [])

	def test_the_next_sale_takes_the_returned_batch(self):
		found, _short = self.run_layers([
			e(PR, "П-1", "2026-01-05", STOCK, "631", 1000, qty_dr=10),
			e(SS, "В-1", "2026-02-10", "902", STOCK, 1000, qty_cr=10),
			e(CR, "ПВ-1", "2026-02-15", "902", STOCK, -200, qty_cr=-2),
			e(PR, "П-2", "2026-02-20", STOCK, "631", 1200, qty_dr=10),
			e(SS, "В-2", "2026-02-25", "902", STOCK, 1, qty_cr=3),
		])
		# повернення старше за П-2: продаж бере 2 шт. повернення по 100 і 1 шт. П-2
		self.assertEqual(found, [[(PR, "П-2"), Decimal(9), Decimal("1080.00")]])

	def test_sale_beyond_the_batches_leaves_a_negative_batch(self):
		found, short = self.run_layers([e(SS, "В-1", "2026-02-10", "902", STOCK, 0, qty_cr=3)])
		self.assertEqual(found, [])
		self.assertEqual([(gap.qty, gap.amount, gap.dr) for gap in short], [(Decimal(3), Decimal(0), "902")])

	def test_the_next_receipt_closes_the_negative_batch(self):
		found, short = self.run_layers([
			e(SS, "В-1", "2026-02-10", "902", STOCK, 0, qty_cr=3),
			e(PR, "П-2", "2026-02-20", STOCK, "631", 1000, qty_dr=10),
		])
		# кількість партії — за мінусом нестачі; вартість — за мінусом оцінки нестачі (0)
		self.assertEqual(found, [[(PR, "П-2"), Decimal(7), Decimal(1000)]])
		self.assertEqual(short, [])

	def test_closing_entries_of_the_receipt_keep_the_queue_equal_to_the_ledger(self):
		batch = {"subconto_cr_kind_3": "batch", "subconto_cr_doctype_3": PR, "subconto_cr_3": "П-2"}
		found, _short = self.run_layers([
			e(SS, "В-1", "2026-02-10", "902", STOCK, 0, qty_cr=3),
			e(PR, "П-2", "2026-02-20", STOCK, "631", 1000, qty_dr=10),
			# ПАР-1: нестача «<не заповнено>» → партія П-2 (нейтральна для черги), ПАР-2: собівартість продажу 300
			e(PR, "П-2", "2026-02-20", STOCK, STOCK, 0, qty_dr=3, qty_cr=3, **batch),
			e(PR, "П-2", "2026-02-20", "902", STOCK, 300, **batch),
		])
		self.assertEqual(found, [[(PR, "П-2"), Decimal(7), Decimal(700)]])


class BatchCase(PostingCase):
	"""Документи-заглушки проводяться справжнім рушієм і записують проводки; політика «партіями при проведенні» увімкнена."""

	def setUp(self):
		super().setUp()
		ledger_batch_subconto.execute()
		self.moments = dict(MOMENTS)
		patcher = mock.patch.object(sb, "_batch_moment", side_effect=lambda b, cache: self.moments.get(b, ("2026-12-01", "")))
		patcher.start()
		self.addCleanup(patcher.stop)
		patcher = mock.patch.object(sales_shipment_cost, "ledger_cost_on_posting", return_value=True)
		patcher.start()
		self.addCleanup(patcher.stop)

	def stock(self, batch=None):
		subconto = [("item", self.item, "Item"), ("warehouse", self.warehouse, "Business Unit")]
		return subconto + ([("batch", batch[1], batch[0])] if batch else [])

	def receipt(self, name, day, qty, amount):
		"""Прибуткова накладна (проводки з партією, як пише проведення)."""
		from frappe.beeone.registers.record_set import RecordSet, register_write

		self.moments[(PR, name)] = (day, "10:00:00")
		row = {"organization": self.payer, "posting_date": day, "posting_time": "10:00:00", "account_dr": STOCK,
			"account_cr": "631", "amount": amount, "qty_dr": qty, "line_no": 1}
		for slot, (kind, value, doctype) in enumerate(self.stock((PR, name)), 1):
			row.update({f"subconto_dr_kind_{slot}": kind, f"subconto_dr_{slot}": value, f"subconto_dr_doctype_{slot}": doctype})
		with register_write():
			RecordSet("Ledger Entry", PR, name).replace([row])

	def sale(self, name, day, qty, post=True):
		doc = make_doc(SS, self.payer, name=name, posting_date=day, operation_kind="sale", counterparty=self.customer,
			contract=self.customer_contract, currency=self.currency, exchange_rate=1, exchange_multiplicity=1,
			warehouse=self.warehouse, docstatus=1, inventory=[{"item": self.item, "stock_owner": "own", "qty": qty,
			"conversion_factor": 1, "amount": 100 * qty, "vat_amount": 20 * qty, "total": 120 * qty, "idx": 1}])
		return doc, self.post(doc) if post else None

	def post(self, doc, registers=None):
		result = entries(doc, registers)
		with ledger_on(registers):
			write_entries(doc, result)
		return result

	def cost_rows(self, result, code="ВН-4Б"):
		return [row for row in result if row["rule_code"] == code]

	def balance(self, batch=False):
		"""Сальдо 281 за товаром: (кількість, сума), за партією — {партія: (кількість, сума)}."""
		rows = frappe.db.sql(
			"""select account_dr, account_cr, amount, qty_dr, qty_cr, subconto_dr_3, subconto_cr_3, subconto_dr_2,
				subconto_cr_2 from `tabLedger Entry` where organization = %s and (account_dr = %s or account_cr = %s)""",
			(self.payer, STOCK, STOCK), as_dict=True)
		out = {}
		for row in rows:
			for side, sign in (("dr", 1), ("cr", -1)):
				if row[f"account_{side}"] != STOCK:
					continue
				key = (row[f"subconto_{side}_3"] or None) if batch else (row[f"subconto_{side}_2"] or None)
				qty, amount = out.get(key, (Decimal(0), Decimal(0)))
				out[key] = (qty + sign * Decimal(str(row[f"qty_{side}"] or 0)), amount + sign * Decimal(str(row.amount or 0)))
		return out


class TestReturnBatch(BatchCase):
	def test_sale_return_sale(self):
		"""AC1: продаж → повернення → продаж: повернення — партія з собівартістю відвантаження, продаж її списує."""
		self.receipt("П-1", "2026-01-05", 10, 1000)
		_doc, sold = self.sale("В-1", "2026-02-10", 10)
		self.assertEqual([(row["amount"], row["subconto_cr"]["batch"]) for row in self.cost_rows(sold)],
			[(Decimal(1000), (PR, "П-1"))])

		ret = make_doc(CR, self.payer, name="ПВ-1", posting_date="2026-02-15", operation_kind="from_customer",
			counterparty=self.customer, contract=self.customer_contract, currency=self.currency, exchange_rate=1,
			exchange_multiplicity=1, warehouse=self.warehouse, base_shipment="В-1", inventory=[])
		# оцінка регістра «Запаси» (150) — інша, ніж собівартість відвантаження (2 × 100)
		returned = self.post(ret, {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": 2, "amount": 150}]})
		pp4 = by_code(returned)["ПП-4"]
		self.assertEqual((pp4["amount"], pp4["qty_cr"]), (Decimal(-200), -2))
		self.assertEqual(pp4["subconto_cr"]["batch"], (CR, "ПВ-1"))
		self.assertEqual(sb.layers(self.payer, STOCK, self.item, "2026-03-01", "10:00:00"), [[(CR, "ПВ-1"), Decimal(2), Decimal(200)]])

		_doc, again = self.sale("В-2", "2026-03-01", 2)
		self.assertEqual([(row["amount"], row["qty_cr"], row["subconto_cr"]["batch"]) for row in self.cost_rows(again)],
			[(Decimal(200), 2, (CR, "ПВ-1"))])
		self.assertEqual(self.balance()[self.warehouse], (Decimal(0), Decimal(0)))


class TestNegativeBatch(BatchCase):
	def test_sale_in_minus_gets_its_cost_from_the_next_receipt(self):
		"""AC2, AC4: продаж у мінус — кількісний рядок; надходження закриває нестачу і доводить собівартість продажу."""
		_doc, sold = self.sale("В-1", "2026-02-10", 3)
		rows = self.cost_rows(sold)
		self.assertEqual([(row["amount"], row["qty_cr"], (row["subconto_cr"] or {}).get("batch")) for row in rows],
			[(Decimal(0), 3, None)])
		self.assertEqual(self.balance()[self.warehouse], (Decimal(-3), Decimal(0)))

		self.moments[(SUR, "ОЗ-1")] = ("2026-02-20", "10:00:00")
		surplus = make_doc(SUR, self.payer, name="ОЗ-1", posting_date="2026-02-20", warehouse=self.warehouse,
			currency=self.currency, inventory=[{"item": self.item, "qty": 10, "conversion_factor": 1, "amount": 1000}])
		received = self.post(surplus)
		close = self.cost_rows(received, "ПАР-1")
		self.assertEqual([(row["account_dr"], row["account_cr"], row["amount"], row["qty_dr"], row["qty_cr"],
			row["subconto_dr"].get("batch"), row["subconto_cr"]["batch"]) for row in close],
			[(STOCK, STOCK, Decimal(0), 3, 3, None, (SUR, "ОЗ-1"))])
		adjust = self.cost_rows(received, "ПАР-2")
		self.assertEqual([(row["account_dr"], row["account_cr"], row["amount"], row.get("qty_cr")) for row in adjust],
			[("902", STOCK, Decimal(300), None)])
		self.assertEqual(adjust[0]["subconto_cr"]["batch"], (SUR, "ОЗ-1"))

		# 281: кількість = регістр «Запаси» складу (−3 + 10), сума — лише за кількістю (7 по 100)
		self.assertEqual(self.balance()[self.warehouse], (Decimal(7), Decimal(700)))
		by_batch = self.balance(batch=True)
		self.assertEqual(by_batch[None], (Decimal(0), Decimal(0)))
		self.assertEqual(by_batch["ОЗ-1"], (Decimal(7), Decimal(700)))
		self.assertEqual(sb.layers(self.payer, STOCK, self.item, "2026-03-01", "10:00:00"), [[(SUR, "ОЗ-1"), Decimal(7), Decimal(700)]])

		_doc, later = self.sale("В-2", "2026-03-01", 7)
		self.assertEqual(sum((row["amount"] for row in self.cost_rows(later)), Decimal(0)), Decimal(700))
		self.assertEqual(self.balance()[self.warehouse], (Decimal(0), Decimal(0)))

	def test_without_the_policy_the_receipt_closes_the_quantity_only(self):
		_doc, _sold = self.sale("В-1", "2026-02-10", 3)
		surplus = make_doc(SUR, self.payer, name="ОЗ-1", posting_date="2026-02-20", warehouse=self.warehouse,
			currency=self.currency, inventory=[{"item": self.item, "qty": 10, "conversion_factor": 1, "amount": 1000}])
		with mock.patch.object(sales_shipment_cost, "ledger_cost_on_posting", return_value=False):
			received = entries(surplus)
		self.assertEqual([row["rule_code"] for row in received if row["rule_code"].startswith("ПАР")], ["ПАР-1"])


class TestSequence(BatchCase):
	def test_back_dated_receipt_recalculates_the_later_sale(self):
		"""AC3: надходження заднім числом → «Відновити послідовність» перераховує собівартість пізнішого продажу."""
		self.receipt("П-1", "2026-01-05", 10, 1000)
		sale, sold = self.sale("В-1", "2026-02-10", 10)
		self.assertEqual(sum((row["amount"] for row in self.cost_rows(sold)), Decimal(0)), Decimal(1000))

		self.receipt("П-0", "2026-01-02", 10, 500)
		real_get_doc, real_exists = frappe.get_doc, frappe.db.exists
		docs = {(SS, "В-1"): sale}
		with mock.patch.object(frappe, "get_doc", side_effect=lambda *a, **k: docs.get(a) if a in list(docs) else real_get_doc(*a, **k)), \
				mock.patch.object(frappe.db, "exists", side_effect=lambda *a, **k: a in list(docs) or real_exists(*a, **k)):
			self.assertEqual(batch_sequence.documents(self.payer, "2026-01-01"), [(PR, "П-0"), (PR, "П-1"), (SS, "В-1")])
			changed = batch_sequence.restore(self.payer, "2026-01-01")
		self.assertEqual(changed, 1)
		rows = frappe.get_all("Ledger Entry", filters={"registrar_type": SS, "registrar": "В-1", "rule_code": "ВН-4Б"},
			fields=["amount", "qty_cr", "subconto_cr_3"])
		self.assertEqual([(Decimal(str(r.amount)), r.qty_cr, r.subconto_cr_3) for r in rows], [(Decimal(500), 10, "П-0")])
		self.assertEqual(self.balance()[self.warehouse], (Decimal(10), Decimal(1000)))

	def test_documents_with_1c_entries_are_not_reposted(self):
		from frappe.beeone.registers.record_set import RecordSet, register_write

		self.receipt("П-1", "2026-01-05", 10, 1000)
		with register_write():
			RecordSet("Ledger Entry", SS, "В-1С").replace([{"organization": self.payer, "posting_date": "2026-02-10",
				"posting_time": "10:00:00", "account_dr": "902", "account_cr": STOCK, "amount": 900, "qty_cr": 10,
				"line_no": 1, "rule_code": "1С", "is_manual": 1, "subconto_cr_kind_1": "item", "subconto_cr_1": self.item,
				"subconto_cr_doctype_1": "Item"}])
		self.assertEqual(batch_sequence.documents(self.payer, "2026-01-01"), [(PR, "П-1")])

	def test_k1_restores_the_sequence_of_its_month(self):
		closing = frappe._dict(organization=self.payer, period="2026-02-01", doctype="Ledger Period Closing", name="ЗП-1")
		with mock.patch.object(batch_sequence, "restore", return_value=2) as restore, \
				mock.patch.object(step_k1, "build_entries", return_value=([], [])), \
				mock.patch.object(step_k1, "write_entries"), mock.patch.object(step_k1, "_kept_entries", return_value=[]):
			result = step_k1.run_k1(closing)
		restore.assert_called_once_with(self.payer, date(2026, 2, 1), date(2026, 2, 28))
		self.assertEqual(result.state, "done")
		self.assertEqual(len(result.messages), 1)


class TestK1(BatchCase):
	def test_k1_does_not_adjust_pp_4_with_the_policy(self):
		"""AC3: ПП-4 бере собівартість відвантаження з партій — К1 її не коригує вдруге."""
		self.assertIn("ПП-4", step_k1.BATCH_RULES)
		ret = make_doc(CR, self.payer, name="ПВ-1", operation_kind="from_customer", counterparty=self.customer,
			contract=self.customer_contract, currency=self.currency, exchange_rate=1, exchange_multiplicity=1,
			warehouse=self.warehouse, inventory=[])
		stock = [{"item": self.item, "warehouse": self.warehouse, "qty": 2, "amount": 150, "line_no": 1}]
		movement = frappe._dict(stock[0], item_variant=None, batch=None)
		with ledger_on({"Stock": stock}):
			self.assertEqual(step_k1._document_entries(ret, movement, Decimal(50), Decimal(200)), [])
			with mock.patch.object(sales_shipment_cost, "ledger_cost_on_posting", return_value=False):
				adjusted = step_k1._document_entries(ret, movement, Decimal(50), Decimal(200))
		# без політики К1 коригує ПП-4 (рядок К1 на суму коригування)
		self.assertEqual([(row["rule_code"], row["amount"]) for row in adjusted], [("К1", Decimal(50))])


class TestZeroCost(BatchCase):
	def test_zero_cost_keeps_the_quantity(self):
		"""AC4: нульова вартість — кількісний рядок без суми (СЗ-1, ВН-4, ПП-4), і він записується."""
		from beeone_app.tests.factories.finance import make_income_expense_item

		with mock.patch.object(sales_shipment_cost, "ledger_cost_on_posting", return_value=False):
			write_off = make_doc(WO, self.payer, name="СП-1", operation_kind="shortage", warehouse=self.warehouse,
				currency=self.currency, department=self.department, expense_item=make_income_expense_item().name)
			stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -3, "amount": 0}]}
			written = self.post(write_off, stock)
			sz1 = by_code(written)["СЗ-1"]
			self.assertEqual((sz1["amount"], sz1["qty_cr"]), (Decimal(0), 3))
			_doc, sold = self.sale("В-1", "2026-02-10", 2, post=False)
			vn4 = by_code(entries(_doc, {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -2, "amount": 0}]}))
			self.assertEqual((vn4["ВН-4"]["amount"], vn4["ВН-4"]["qty_cr"]), (Decimal(0), 2))
		ret = make_doc(CR, self.payer, name="ПВ-2", operation_kind="from_customer", counterparty=self.customer,
			contract=self.customer_contract, currency=self.currency, exchange_rate=1, exchange_multiplicity=1,
			warehouse=self.warehouse, inventory=[])
		pp4 = by_code(entries(ret, {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": 2, "amount": 0}]}))["ПП-4"]
		self.assertEqual((pp4["amount"], pp4["qty_cr"]), (Decimal(0), -2))
		self.assertEqual(self.balance()[self.warehouse], (Decimal(-3), Decimal(0)))


if __name__ == "__main__":
	unittest.main()
