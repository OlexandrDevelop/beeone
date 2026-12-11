# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2834 (docs/склад/уцінка-запасів.md, НП(С)БО 9 п. 24-28): уцінка запасів до чистої вартості реалізації.

- AC1: «Уцінка запасів» проводить Дт 946 Кт 281 з партією (УЦ-1) і зменшує вартість партії; наступний продаж (ВН-4Б)
  списує уцінену вартість;
- AC2: відновлення (УЦ-2) — Дт 281 Кт 719, не більше попередньої уцінки партії (за мінусом частки проданої кількості);
- AC3: експрес-перевірка `writedown_candidates` показує номенклатуру, продану нижче собівартості залишку; docs описують
  документ.

Документ — справжній (insert / submit, проводки пише рушій); прибуткові накладні — проводки з партією (як у T-2822), тому
посилання на партію не перевіряються (`ignore_links`).
"""

from decimal import Decimal
from pathlib import Path
from unittest import mock

import frappe

from beeone_app.ledger import express_check
from beeone_app.ledger import stock_batches as sb
from beeone_app.ledger.postings import sales_shipment_cost
from beeone_app.tests.ledger.test_t2822_batches import PR, STOCK, BatchCase

DOCTYPE = "Inventory Writedown"


class WritedownCase(BatchCase):
	def writedown(self, day, kind="writedown", nrv=None, rows=None, item=None):
		"""Документ на `day`: рядки — «Заповнити партіями» (ЧВР = `nrv` для всіх) або `rows`."""
		doc = frappe.get_doc({"doctype": DOCTYPE, "organization": self.payer, "posting_date": day, "posting_time": "23:00:00",
			"operation_kind": kind})
		doc.flags.ignore_links = True
		if rows is None:
			doc.fill_batches(item=item)
			for row in doc.items:
				row.net_realizable_value = nrv
		else:
			for row in rows:
				doc.append("items", {"item": self.item, "warehouse": self.warehouse, "batch_type": PR, **row})
		doc.insert(ignore_permissions=True)
		doc.submit()
		return doc

	def entries_of(self, doc):
		return frappe.get_all("Ledger Entry", filters={"registrar_type": DOCTYPE, "registrar": doc.name},
			fields=["rule_code", "account_dr", "account_cr", "amount", "qty_dr", "qty_cr", "subconto_dr_3", "subconto_cr_3",
				"subconto_dr_doctype_3", "subconto_cr_doctype_3", "subconto_cr_1", "subconto_dr_1"],
			order_by="line_no")


class TestWritedown(WritedownCase):
	def test_writedown_reduces_the_batch_and_the_next_sale_takes_it(self):
		"""AC1: Дт 946 Кт 281 (партія П-1) 400; партія 10 шт. — 600; продаж 4 шт. списує 240."""
		self.receipt("П-1", "2026-01-05", 10, 1000)
		doc = self.writedown("2026-01-31", nrv=600)
		self.assertEqual([(row.batch, row.qty, row.book_value, row.amount) for row in doc.items], [("П-1", 10, 1000, 400)])
		self.assertEqual(doc.total_amount, 400)

		entries = self.entries_of(doc)
		self.assertEqual([(e.rule_code, e.account_dr, e.account_cr, Decimal(str(e.amount)), e.qty_cr, e.subconto_cr_1,
			e.subconto_cr_doctype_3, e.subconto_cr_3) for e in entries],
			[("УЦ-1", "946", STOCK, Decimal(400), 0, self.item, PR, "П-1")])
		self.assertEqual(sb.layers(self.payer, STOCK, self.item, "2026-02-01", "10:00:00"), [[(PR, "П-1"), Decimal(10), Decimal(600)]])
		self.assertEqual(self.balance()[self.warehouse], (Decimal(10), Decimal(600)))

		_sale, sold = self.sale("В-1", "2026-02-10", 4)
		self.assertEqual([(row["amount"], row["qty_cr"], row["subconto_cr"]["batch"]) for row in self.cost_rows(sold)],
			[(Decimal(240), 4, (PR, "П-1"))])
		self.assertEqual(self.balance()[self.warehouse], (Decimal(6), Decimal(360)))

	def test_writedown_of_one_batch_leaves_the_others(self):
		"""FIFO: уцінена лише друга партія; продаж спершу бере першу за повною вартістю, потім уцінену."""
		self.receipt("П-1", "2026-01-05", 5, 500)
		self.receipt("П-2", "2026-01-10", 5, 600)
		doc = self.writedown("2026-01-31", rows=[{"batch": "П-2", "net_realizable_value": 350}])
		self.assertEqual([(row.batch, row.book_value, row.amount) for row in doc.items], [("П-2", 600, 250)])
		_sale, sold = self.sale("В-1", "2026-02-10", 7)
		self.assertEqual(sorted((row["subconto_cr"]["batch"][1], row["amount"]) for row in self.cost_rows(sold)),
			[("П-1", Decimal(500)), ("П-2", Decimal(140))])

	def test_writedown_is_refused_when_nothing_to_write_down(self):
		self.receipt("П-1", "2026-01-05", 10, 1000)
		with self.assertRaisesRegex(frappe.ValidationError, "уцінка не потрібна"):
			self.writedown("2026-01-31", nrv=1000)
		with self.assertRaisesRegex(frappe.ValidationError, "немає в залишку"):
			self.writedown("2026-01-31", rows=[{"batch": "П-9", "net_realizable_value": 0}])

	def test_writedown_needs_the_batch_policy(self):
		"""Без політики «партіями при проведенні» продаж не бере вартість партій — документ не проводиться."""
		self.receipt("П-1", "2026-01-05", 10, 1000)
		with mock.patch.object(sales_shipment_cost, "ledger_cost_on_posting", return_value=False), \
				self.assertRaisesRegex(frappe.ValidationError, "партіями при проведенні"):
			self.writedown("2026-01-31", nrv=600)

	def test_cancel_restores_the_batch(self):
		self.receipt("П-1", "2026-01-05", 10, 1000)
		doc = self.writedown("2026-01-31", nrv=600)
		doc.cancel()
		self.assertEqual(self.entries_of(doc), [])
		self.assertEqual(sb.layers(self.payer, STOCK, self.item, "2026-02-01", "10:00:00"), [[(PR, "П-1"), Decimal(10), Decimal(1000)]])


class TestReversal(WritedownCase):
	def test_reversal_is_limited_by_the_previous_writedown(self):
		"""AC2: уцінка 400 на 10 шт., продано 4 — лишається 240; відновлення 40, потім ще не більше 200; Кт 719."""
		self.receipt("П-1", "2026-01-05", 10, 1000)
		self.writedown("2026-01-31", nrv=600)
		self.sale("В-1", "2026-02-10", 4)

		first = self.writedown("2026-02-28", kind="reversal", nrv=400)
		self.assertEqual([(row.qty, row.book_value, row.writedown_balance, row.amount) for row in first.items],
			[(6, 360, 240, 40)])
		self.assertEqual([(e.rule_code, e.account_dr, e.account_cr, Decimal(str(e.amount)), e.qty_dr, e.subconto_dr_3)
			for e in self.entries_of(first)], [("УЦ-2", STOCK, "719", Decimal(40), 0, "П-1")])

		second = self.writedown("2026-03-31", kind="reversal", nrv=1000)
		self.assertEqual([(row.book_value, row.writedown_balance, row.amount) for row in second.items], [(400, 200, 200)])
		# собівартість повернулася до первісної (6 × 100), не вище
		self.assertEqual(sb.layers(self.payer, STOCK, self.item, "2026-04-01", "10:00:00"), [[(PR, "П-1"), Decimal(6), Decimal(600)]])

		# уцінку відновлено повністю: заповнення не бере партію, ручний рядок не проводиться
		empty = frappe.get_doc({"doctype": DOCTYPE, "organization": self.payer, "posting_date": "2026-04-30",
			"posting_time": "23:00:00", "operation_kind": "reversal"})
		empty.fill_batches()
		self.assertEqual(empty.items, [])
		with self.assertRaisesRegex(frappe.ValidationError, "раніше не уцінювали"):
			self.writedown("2026-04-30", kind="reversal", rows=[{"batch": "П-1", "net_realizable_value": 900}])

	def test_reversal_without_a_writedown_is_refused(self):
		self.receipt("П-1", "2026-01-05", 10, 1000)
		with self.assertRaisesRegex(frappe.ValidationError, "раніше не уцінювали"):
			self.writedown("2026-01-31", kind="reversal", rows=[{"batch": "П-1", "net_realizable_value": 1200}])


class TestExpressCheck(WritedownCase):
	def shipment(self, item, qty, amount, day="2026-02-10"):
		"""Проведена видаткова накладна в базі (лише те, що читає перевірка)."""
		name = f"В-T2834-{frappe.generate_hash(length=6)}"
		frappe.get_doc({"doctype": "Sales Shipment", "name": name, "organization": self.payer, "posting_date": day,
			"posting_time": "10:00:00", "operation_kind": "sale", "currency": self.currency, "exchange_rate": 1,
			"exchange_multiplicity": 1, "docstatus": 1, "counterparty": self.customer, "warehouse": self.warehouse}).db_insert()
		frappe.get_doc({"doctype": "Sales Shipment Inventory", "name": frappe.generate_hash(length=10), "parent": name,
			"parenttype": "Sales Shipment", "parentfield": "inventory", "idx": 1, "item": item, "qty": qty,
			"conversion_factor": 1, "amount": amount, "vat_amount": amount * 0.2, "total": amount * 1.2,
			"stock_owner": "own"}).db_insert()

	def candidates(self):
		problems = express_check.run_checks(self.payer, "2026-02-01", "2026-02-28", groups=["Сальдо"])
		return [(p["document"], p["severity"]) for p in problems if p["code"] == "writedown_candidates"]

	def test_sales_below_cost_show_the_candidates(self):
		"""AC3: продаж по 80 без ПДВ при собівартості залишку 100 — кандидат; по 120 — ні; після уцінки до 70 — ні."""
		self.receipt("П-1", "2026-01-05", 10, 1000)
		self.shipment(self.item, 4, 320)
		self.assertEqual(self.candidates(), [(self.item, "Попередження")])
		problem = express_check.writedown_candidates(self.payer, "2026-02-01", "2026-02-28")[0]
		self.assertIn("80,00", problem["message"])
		self.assertIn("100,00", problem["message"])

		self.writedown("2026-01-31", nrv=700)
		self.assertEqual(self.candidates(), [])

	def test_sales_above_cost_are_not_candidates(self):
		self.receipt("П-1", "2026-01-05", 10, 1000)
		self.shipment(self.item, 4, 480)
		self.assertEqual(self.candidates(), [])


class TestDocs(WritedownCase):
	def test_docs_describe_the_document(self):
		"""AC3: docs/склад/уцінка-запасів.md описує документ, проводки, межу відновлення, перевірку й податкові різниці."""
		root = Path(frappe.get_app_path("beeone_app")).parent / "docs"
		text = (root / "склад" / "уцінка-запасів.md").read_text(encoding="utf-8")
		for expected in ("Inventory Writedown", "УЦ-1", "УЦ-2", "946", "719", "Попередня уцінка", "writedown_candidates",
				"Податкові різниці", "п. 28"):
			self.assertIn(expected, text)
		table = (root / "бухоблік" / "проводки-документів.md").read_text(encoding="utf-8")
		self.assertIn("| УЦ-1 | [Уцінка запасів](../склад/уцінка-запасів.md)", table)
