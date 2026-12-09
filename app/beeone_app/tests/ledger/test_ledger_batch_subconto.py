# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Субконто «Партії» рахунків запасів, як «Партии» 1С УТП (docs/бухоблік/партії-запасів-бухобліку.md).

Надходження відкриває партію (сам документ), Кт рахунку запасів ділиться за партіями FIFO, переміщення зберігає партію,
ОСВ по рахунку групує за партіями, патч історії бере партії з дзеркала 1С і повторно нічого не змінює.
"""

import json
import os
import shutil
import tempfile
import uuid
from decimal import Decimal
from unittest import mock

import frappe
from frappe.beeone.registers.record_set import RecordSet, register_write

from beeone_app.ledger import stock_batches as sb
from beeone_app.patches import ledger_batch_history, ledger_batch_subconto
from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class

PostingCase = posting_case_class()
PR = "Purchase Receipt"
STOCK = "281"


def kinds(code):
	return [row.subconto_kind for row in frappe.get_doc("Ledger Account", code).subconto]


def put(organization, registrar, date, dr=None, cr=None, amount=0, qty_dr=0, qty_cr=0, dr_subconto=(), cr_subconto=()):
	"""Проводки одного реєстратора (DocType, ім'я); ``*_subconto`` — [(вид, значення, DocType)] за слотами рахунку."""
	row = {"organization": organization, "posting_date": date, "posting_time": "10:00:00", "account_dr": dr,
		"account_cr": cr, "amount": amount, "qty_dr": qty_dr, "qty_cr": qty_cr, "line_no": 1}
	for side, values in (("dr", dr_subconto), ("cr", cr_subconto)):
		for slot, (kind, value, doctype) in enumerate(values, 1):
			row[f"subconto_{side}_kind_{slot}"] = kind
			row[f"subconto_{side}_{slot}"] = value
			row[f"subconto_{side}_doctype_{slot}"] = doctype or ""
	with register_write():
		RecordSet("Ledger Entry", registrar[0], registrar[1]).append([row])


def batch(entry, side):
	return (entry.get(f"subconto_{side}") or {}).get("batch")


class BatchCase(PostingCase):
	def setUp(self):
		super().setUp()
		ledger_batch_subconto.execute()
		self.moments = {(PR, "П-1"): ("2026-01-05", "10:00:00"), (PR, "П-2"): ("2026-02-05", "10:00:00")}
		patcher = mock.patch.object(sb, "_batch_moment", side_effect=lambda b, cache: self.moments.get(b, ("2026-03-01", "")))
		patcher.start()
		self.addCleanup(patcher.stop)

	def stock(self, item=None, warehouse=None, with_batch=None):
		values = [("item", item or self.item, "Item"), ("warehouse", warehouse or self.warehouse, "Business Unit")]
		if with_batch:
			values.append(("batch", with_batch[1], with_batch[0]))
		return values

	def two_receipts(self, with_batches=False):
		"""П-1: 10 шт. по 100, П-2: 10 шт. по 120 — на рахунку 281 організації-платника (без субконто «Партії», як до
		нього, або з ним)."""
		for name, date, amount in (("П-1", "2026-01-05", 1000), ("П-2", "2026-02-05", 1200)):
			subconto = self.stock(with_batch=(PR, name) if with_batches else None)
			put(self.payer, (PR, name), date, dr=STOCK, cr="631", amount=amount, qty_dr=10, dr_subconto=subconto)


class TestChart(BatchCase):
	def test_kind_and_stock_accounts(self):
		self.assertTrue(frappe.db.get_value("Subconto Kind", "batch", "is_dynamic"))
		self.assertEqual(kinds("281"), ["item", "warehouse", "batch"])
		self.assertEqual(kinds("283"), ["item", "counterparty", "batch"])
		# 1521: «Необоротні активи», «Номенклатура», «Склади» — четвертого слота немає
		self.assertNotIn("batch", kinds("1521") if frappe.db.exists("Ledger Account", "1521") else [])

	def test_patch_is_repeatable(self):
		before = kinds("281")
		result = ledger_batch_subconto.execute()
		self.assertEqual(kinds("281"), before)
		self.assertNotIn("281", result["added"])


class TestPostings(BatchCase):
	def test_receipt_opens_a_batch(self):
		doc = make_doc("Stock Surplus", self.payer, warehouse=self.warehouse, currency=self.currency,
			inventory=[{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 150}])
		entry = by_code(entries(doc))["ОЗ-1"]
		self.assertEqual(entry["account_dr"], STOCK)
		self.assertEqual(batch(entry, "dr"), ("Stock Surplus", doc.name))
		self.assertEqual(entry["subconto_dr"]["item"], self.item)

	def test_credit_is_split_by_fifo_batches(self):
		from beeone_app.tests.factories.finance import make_income_expense_item

		self.two_receipts()
		doc = make_doc("Stock Write-off", self.payer, operation_kind="shortage", warehouse=self.warehouse,
			currency=self.currency, department=self.department, expense_item=make_income_expense_item().name)
		stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -15, "amount": -1500}]}
		rows = [e for e in entries(doc, stock) if e["rule_code"] == "СЗ-1"]
		self.assertEqual([(batch(e, "cr"), e["qty_cr"]) for e in rows], [((PR, "П-1"), 10), ((PR, "П-2"), 5)])
		# без політики «партіями при проведенні» сума — з регістру «Запаси», ділиться за вартістю частин партій
		self.assertEqual([e["amount"] for e in rows], [Decimal("937.50"), Decimal("562.50")])
		self.assertEqual(sum(e["amount"] for e in rows), Decimal(1500))

	def test_credit_beyond_the_batches_leaves_the_rest_without_batch(self):
		from beeone_app.tests.factories.finance import make_income_expense_item

		self.two_receipts()
		doc = make_doc("Stock Write-off", self.payer, operation_kind="shortage", warehouse=self.warehouse,
			currency=self.currency, department=self.department, expense_item=make_income_expense_item().name)
		stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -25, "amount": -2500}]}
		rows = [e for e in entries(doc, stock) if e["rule_code"] == "СЗ-1"]
		self.assertEqual([(batch(e, "cr"), e["qty_cr"]) for e in rows], [((PR, "П-1"), 10), ((PR, "П-2"), 10), (None, 5)])
		self.assertEqual(sum(e["amount"] for e in rows), Decimal(2500))

	def test_known_batches_of_the_history_are_followed(self):
		"""Кт історії з партією (як у проводках 1С) списує саме її, а не найстарішу."""
		from beeone_app.tests.factories.finance import make_income_expense_item

		self.two_receipts()
		put(self.payer, ("Sales Shipment", "В-1"), "2026-02-10", dr="902", cr=STOCK, amount=600, qty_cr=5,
			cr_subconto=self.stock(with_batch=(PR, "П-2")))
		doc = make_doc("Stock Write-off", self.payer, operation_kind="shortage", warehouse=self.warehouse,
			currency=self.currency, department=self.department, expense_item=make_income_expense_item().name)
		stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -12, "amount": -1300}]}
		rows = [e for e in entries(doc, stock) if e["rule_code"] == "СЗ-1"]
		self.assertEqual([(batch(e, "cr"), e["qty_cr"]) for e in rows], [((PR, "П-1"), 10), ((PR, "П-2"), 2)])

	def test_transfer_keeps_the_batch(self):
		from beeone_app.tests.factories.company import make_business_unit

		self.two_receipts()
		receiver = make_business_unit(unit_type="warehouse").name
		doc = make_doc("Stock Transfer", self.payer, operation_kind="between_warehouses", warehouse=self.warehouse,
			warehouse_to=receiver, currency=self.currency, department=self.department)
		stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -12, "amount": -1240}]}
		rows = [e for e in entries(doc, stock) if e["rule_code"] == "ПЗ-1"]
		self.assertEqual([(batch(e, "cr"), batch(e, "dr"), e["qty_cr"], e["qty_dr"]) for e in rows],
			[((PR, "П-1"), (PR, "П-1"), 10, 10), ((PR, "П-2"), (PR, "П-2"), 2, 2)])
		self.assertEqual([e["subconto_dr"]["warehouse"] for e in rows], [receiver, receiver])
		self.assertEqual(sum(e["amount"] for e in rows), Decimal(1240))

	def test_layers_after_the_transfer_are_the_same(self):
		"""Переміщення з партіями нейтральне для черги партій рахунку."""
		self.two_receipts()
		put(self.payer, ("Stock Transfer", "ПМ-1"), "2026-02-10", dr=STOCK, cr=STOCK, amount=1000, qty_dr=10, qty_cr=10,
			dr_subconto=self.stock(with_batch=(PR, "П-1")), cr_subconto=self.stock(with_batch=(PR, "П-1")))
		found = sb.layers(self.payer, STOCK, self.item, "2026-03-01", "10:00:00")
		self.assertEqual([(b, q) for b, q, _a in found], [((PR, "П-1"), Decimal(10)), ((PR, "П-2"), Decimal(10))])


class TestReport(BatchCase):
	def test_trial_balance_of_281_by_batches(self):
		from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as report

		self.two_receipts(with_batches=True)
		put(self.payer, ("Sales Shipment", "В-1"), "2026-02-10", dr="902", cr=STOCK, amount=1300, qty_cr=12,
			cr_subconto=self.stock(with_batch=(PR, "П-1")))
		_columns, rows, _header = report.execute({"account": STOCK, "organizations": [self.payer],
			"date_from": "2026-01-01", "date_to": "2026-02-28", "levels": ["batch"], "with_quantity": 1})
		by_batch = {row.get("group_value"): row for row in rows if "П-" in str(row.get("group_value") or "")}
		self.assertEqual(len(by_batch), 2, rows)
		self.assertFalse([row for row in rows if row.get("group_value") == "<не заповнено>"], rows)
		closing = {key: Decimal(str(row.get("closing_dr") or 0)) - Decimal(str(row.get("closing_cr") or 0))
			for key, row in by_batch.items()}
		self.assertEqual(sorted(closing.values()), [Decimal(-300), Decimal(1200)])

	def test_variant_stock_by_batches(self):
		from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as report

		self.assertIn(report.VARIANT_BATCHES, report.available_variants(STOCK))
		filters = frappe._dict(account=STOCK, variant=report.VARIANT_BATCHES)
		report.apply_variant(filters)
		self.assertEqual((filters.levels, filters.with_quantity), (["item", "batch"], 1))
		self.assertIn("batch", report.account_levels(STOCK, ["item", "batch"]))


class TestHistoryPatch(BatchCase):
	"""Патч історії на маленькому дзеркалі 1С: складена проводка продажу ділиться за партіями 1С."""

	def setUp(self):
		super().setUp()
		self.mirror = tempfile.mkdtemp(prefix="onec-mirror-")
		self.addCleanup(shutil.rmtree, self.mirror, True)
		ref = lambda: str(uuid.uuid4())  # noqa: E731
		self.refs = {name: ref() for name in ("281", "902", "item", "sale", "pr1", "pr2", "kind_item")}
		chart = [{"_type": "ПланСчетов.Хозрасчетный", "Ссылка": {"type": "ПланСчетов.Хозрасчетный", "ref": self.refs[c]},
			"Код": c} for c in ("281", "902")]
		account = lambda code: {"type": "ПланСчетов.Хозрасчетный", "ref": self.refs[code]}  # noqa: E731
		kind = lambda r: {"type": "ПланВидовХарактеристик.ВидыСубконтоХозрасчетные", "ref": r}  # noqa: E731

		def row(number, receipt, amount, qty):
			return {"_type": "РегистрБухгалтерии.Хозрасчетный", "Период": "2026-02-10T10:00:00", "НомерСтроки": number,
				"Регистратор": {"type": "Документ.РеализацияТоваровУслуг", "ref": self.refs["sale"]}, "Активность": True,
				"СчетДт": account("902"), "СчетКт": account("281"),
				"СубконтоКт1": {"type": "Справочник.Номенклатура", "ref": self.refs["item"]},
				"ВидСубконтоКт1": kind(self.refs["kind_item"]),
				"СубконтоКт2": {"type": "Документ.ПоступлениеТоваровУслуг", "ref": self.refs[receipt]},
				"ВидСубконтоКт2": kind(ledger_batch_history.ONEC_BATCH),
				"Сумма": amount, "КоличествоКт": qty}

		for folder, records in (("accounts", chart), ("accounting", [row(1, "pr1", 700, 7), row(2, "pr2", 600, 5)])):
			os.makedirs(os.path.join(self.mirror, folder))
			with open(os.path.join(self.mirror, folder, "Хозрасчетный.jsonl"), "w", encoding="utf-8") as fh:
				fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
		frappe.db.sql("""create table if not exists utp_map (onec_type varchar(200) not null, onec_ref varchar(80) not null,
			doctype varchar(140) not null, docname varchar(200) not null, primary key (onec_type, onec_ref))""")
		self.sale = ("Sales Shipment", f"В-{self.refs['sale'][:8]}")
		for onec_type, key, target in (
			("Документ.РеализацияТоваровУслуг", "sale", self.sale),
			("Справочник.Номенклатура", "item", ("Item", self.item)),
			("Документ.ПоступлениеТоваровУслуг", "pr1", (PR, "П-1")),
			("Документ.ПоступлениеТоваровУслуг", "pr2", (PR, "П-2")),
		):
			frappe.db.sql("insert into utp_map (onec_type, onec_ref, doctype, docname) values (%s, %s, %s, %s)",
				(onec_type, self.refs[key], *target))
		# the load of 1C collapsed the two rows of 1C into one entry (no «Партії» in the chart then)
		put(self.payer, self.sale, "2026-02-10", dr="902", cr=STOCK, amount=1300, qty_cr=12,
			cr_subconto=[("item", self.item, "Item")])

	def sale_rows(self):
		return frappe.get_all("Ledger Entry", filters={"registrar_type": self.sale[0], "registrar": self.sale[1]},
			fields=["amount", "qty_cr", "subconto_cr_3", "subconto_cr_kind_3", "subconto_cr_doctype_3"], order_by="line_no")

	def credit_281(self):
		return frappe.db.sql("""select coalesce(sum(credit), 0) from `tabLedger Totals`
			where organization = %s and account = %s""", (self.payer, STOCK))[0][0]

	def test_dry_run_counts_and_changes_nothing(self):
		result = ledger_batch_history.dry_run(self.mirror)
		self.assertEqual((result["entries_filled"], result["rows_written"], result["registrars_changed"]), (1, 2, 1))
		self.assertEqual(len(self.sale_rows()), 1)

	def test_execute_fills_the_batches_and_is_repeatable(self):
		credit = self.credit_281()
		with mock.patch.object(frappe.db, "commit"):
			ledger_batch_history.execute(self.mirror)
		rows = self.sale_rows()
		self.assertEqual([(Decimal(str(r.amount)), r.qty_cr, r.subconto_cr_kind_3, r.subconto_cr_doctype_3, r.subconto_cr_3)
			for r in rows], [(Decimal(700), 7, "batch", PR, "П-1"), (Decimal(600), 5, "batch", PR, "П-2")])
		self.assertEqual(self.credit_281(), credit, "the totals of 281 do not change")
		with mock.patch.object(frappe.db, "commit"):
			again = ledger_batch_history.execute(self.mirror)
		self.assertEqual(again.get("registrars_changed", 0), 0)
		self.assertEqual(again["entries_already_filled"], 2)
		self.assertEqual(len(self.sale_rows()), 2)
