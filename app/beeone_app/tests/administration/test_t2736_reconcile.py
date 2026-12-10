# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2736: звірка з 1С (docs/інтеграції/звірка-з-1С.md) — дзеркало приймає проводки 1С пакета, звірка проводок
документа (категорії, кілька документів BeeOne на документ 1С, організація без бухобліку), підсумки 1С проти BeeOne."""

import json
import os
import tempfile
from unittest.mock import patch

import frappe

from beeone_app.ledger import parity
from beeone_app.migration.utp import reconcile, sync
from beeone_app.tests.base import BeeOneTestCase

ACC = "РегистрБухгалтерии.Хозрасчетный"


def write(path, rel, records):
	os.makedirs(os.path.dirname(os.path.join(path, rel)), exist_ok=True)
	with open(os.path.join(path, rel), "w", encoding="utf-8") as fh:
		for r in records:
			fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def entry(registrar, dr, cr, amount):
	return {"_type": ACC, "Регистратор": {"type": "Документ.РеализацияТоваровУслуг", "ref": registrar},
		"СчетДт": {"type": "ПланСчетов.Хозрасчетный", "ref": dr}, "СчетКт": {"type": "ПланСчетов.Хозрасчетный", "ref": cr},
		"Сумма": amount, "Активность": True, "Период": "2026-11-10T10:00:00"}


class TestMirrorAccounting(BeeOneTestCase):
	def test_packet_entries_replace_their_documents(self):
		mirror, delta = tempfile.mkdtemp(), tempfile.mkdtemp()
		write(mirror, "accounting/Хозрасчетный.jsonl", [entry("d-1", "a", "b", 10), entry("d-2", "a", "b", 20), entry("d-3", "a", "b", 30)])
		write(delta, "documents/РеализацияТоваровУслуг.jsonl", [{"_type": "Документ.РеализацияТоваровУслуг", "Ссылка": {"ref": "d-1"}}])
		write(delta, "accounting/Хозрасчетный.jsonl", [entry("d-1", "a", "b", 11)])
		pkg = sync.OverlayPackage(mirror, delta, {"deleted": {"Документ.РеализацияТоваровУслуг": ["d-3"]}})
		got = sorted((r["Регистратор"]["ref"], r["Сумма"]) for r in pkg.records(ACC))
		self.assertEqual(got, [("d-1", 11), ("d-2", 20)])
		pkg.merge()
		got = sorted((r["Регистратор"]["ref"], r["Сумма"]) for r in sync.read_jsonl(os.path.join(mirror, "accounting", "Хозрасчетный.jsonl")))
		self.assertEqual(got, [("d-1", 11), ("d-2", 20)])

	def test_packet_without_entries_keeps_the_mirror(self):
		mirror, delta = tempfile.mkdtemp(), tempfile.mkdtemp()
		write(mirror, "accounting/Хозрасчетный.jsonl", [entry("d-1", "a", "b", 10)])
		write(delta, "documents/РеализацияТоваровУслуг.jsonl", [{"_type": "Документ.РеализацияТоваровУслуг", "Ссылка": {"ref": "d-1"}}])
		pkg = sync.OverlayPackage(mirror, delta, {})
		self.assertEqual([r["Сумма"] for r in pkg.records(ACC)], [10])


class FakeAccounts:
	def of(self, v):
		return {"r361": "361", "r702": "702", "r6432": "6432", "r643": "643"}.get((v or {}).get("ref"))

	def code(self, code):
		return code


class TestDocumentCheck(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		self.org = frappe.db.get_value("Organization", {}) or frappe.get_doc({"doctype": "Organization", "title": "Т"}).name

	def check(self, onec, beeone, targets=(("Sales Shipment", "SS-1"),), ref="d-1", orgs=None):
		rows = [entry(ref, dr, cr, a) for dr, cr, a in onec]
		with patch.object(reconcile, "beeone_targets", lambda t, r: list(targets)), \
				patch.object(reconcile, "beeone_entries", lambda t: [{"account_dr": d, "account_cr": c, "amount": a} for d, c, a in beeone]):
			return reconcile.save_check("Документ.РеализацияТоваровУслуг", ref, "Реализация Р-1 від 2026-11-10", self.org,
				"2026-11-10", rows, FakeAccounts(), orgs={self.org} if orgs is None else orgs)

	def test_categories(self):
		self.assertEqual(self.check([("r361", "r702", 1200)], [("361", "702", 1200)]), parity.EQUAL)
		self.assertEqual(self.check([("r702", "r6432", 200)], [("702", "643", 200)], ref="d-2"), parity.SUBACCOUNT)
		self.assertEqual(self.check([("r361", "r702", 1200)], [("361", "702", 1199.5)], ref="d-3"), parity.AMOUNTS)
		self.assertEqual(self.check([("r361", "r702", 1200)], [], targets=(), ref="d-4"), parity.NO_HF)
		self.assertEqual(self.check([], [("361", "702", 5)], ref="d-5"), parity.NO_1C)
		rec = frappe.get_doc(reconcile.CHECK, {"onec_ref": "d-3"})
		self.assertEqual((rec.onec_total, rec.beeone_total), (1200, 1199.5))
		self.assertIn("Sales Shipment SS-1", rec.beeone_documents)
		self.assertTrue(rec.difference)

	def test_one_record_per_document_and_skips(self):
		self.check([("r361", "r702", 1200)], [("361", "702", 1000)])
		self.check([("r361", "r702", 1200)], [("361", "702", 1200)])
		self.assertEqual(frappe.db.count(reconcile.CHECK, {"onec_ref": "d-1"}), 1)
		self.assertEqual(frappe.db.get_value(reconcile.CHECK, {"onec_ref": "d-1"}, "category"), parity.EQUAL)
		# організація без бухобліку в BeeOne і документ без проводок — без запису (наявний прибирається)
		self.assertIsNone(self.check([("r361", "r702", 1200)], [], orgs=set()))
		self.assertFalse(frappe.db.exists(reconcile.CHECK, {"onec_ref": "d-1"}))
		self.assertIsNone(self.check([], [], ref="d-9"))


class TestTotals(BeeOneTestCase):
	def test_cumulate_carries_balance_over_quiet_months(self):
		turns = {(("o", "w1"), "2026-09"): 10, (("o", "w1"), "2026-11"): -4, (("o", "w2"), "2026-10"): 3}
		self.assertEqual(reconcile._cumulate(turns), {(("o", "w1"), "2026-09"): 10, (("o", "w1"), "2026-10"): 10,
			(("o", "w1"), "2026-11"): 6, (("o", "w2"), "2026-10"): 3, (("o", "w2"), "2026-11"): 3})

	def test_payroll_totals_against_beeone(self):
		path = tempfile.mkdtemp()
		org = {"type": "Справочник.Организации", "ref": "o-1"}
		write(path, "payroll_months.jsonl", [
			{"Организация": org, "Период": "2026-10-01T00:00:00", "Приход": 100, "Расход": 40},
			{"Организация": org, "Период": "2026-11-01T00:00:00", "Приход": 50, "Расход": 60}])
		write(path, "payroll_now.jsonl", [{"Организация": org, "Сотрудник": {"type": "Справочник.СотрудникиОрганизаций", "ref": "e-1"}, "Сумма": 50}])

		def sql(query, *args, **kwargs):
			if "to_char" in query:
				return [("ORG", "2026-10", 60.0), ("ORG", "2026-11", -20.0)]
			return [("ORG", "EMP", 40.0)]

		with patch.object(reconcile.Refs, "get", lambda self, t, v: {"o-1": "ORG", "e-1": "EMP"}.get((v or {}).get("ref"))), \
				patch.object(reconcile, "_label", lambda dt, name, field="title": name), \
				patch.object(reconcile.frappe.db, "sql", side_effect=sql):
			rows = reconcile.compare_payroll(path)
		by = {(r["month"], r["object"]): r for r in rows}
		self.assertFalse(by[("2026-10", "залишок на кінець місяця")]["different"])  # 60 = 60
		self.assertTrue(by[("2026-11", "залишок на кінець місяця")]["different"])  # 1С 50, BeeOne 40
		self.assertEqual(by[("2026-11", "залишок на кінець місяця")]["difference"], -10)
		self.assertEqual((by[("зараз", "EMP")]["onec"], by[("зараз", "EMP")]["beeone"]), (50, 40))

	def test_save_totals_replaces_previous(self):
		root = tempfile.mkdtemp()
		write(root, "totals/ledger.jsonl", [{"Счет": "361"}])
		target = tempfile.mkdtemp()
		with patch.object(reconcile, "totals_path", lambda: os.path.join(target, "onec-totals")):
			self.assertTrue(reconcile.save_totals(root))
			self.assertEqual(len(reconcile._totals("ledger")), 1)
			self.assertIn("received_at", reconcile.totals_meta())
			self.assertFalse(reconcile.save_totals(tempfile.mkdtemp()))


class TestLedgerTotals(BeeOneTestCase):
	def test_ledger_without_closings_and_mirror_completeness(self):
		mirror = tempfile.mkdtemp()
		write(mirror, "accounts/Хозрасчетный.jsonl", [{"_type": "ПланСчетов.Хозрасчетный", "Ссылка": {"ref": "r361"}, "Код": "361"},
			{"_type": "ПланСчетов.Хозрасчетный", "Ссылка": {"ref": "r702"}, "Код": "702"}])
		org = {"type": "Справочник.Организации", "ref": "o-1"}
		sale = entry("d-1", "r361", "r702", 100)
		closing = dict(entry("c-1", "r702", "r361", 30), Регистратор={"type": "Документ.ЗакрытиеМесяца", "ref": "c-1"})
		write(mirror, "accounting/Хозрасчетный.jsonl", [dict(sale, Организация=org), dict(closing, Организация=org)])
		totals = tempfile.mkdtemp()
		# підсумок 1С за 361 Дт — 100 (як у дзеркалі), за 702 Кт — 150 (у дзеркалі 100: бракує документа)
		write(totals, "ledger.jsonl", [{"Организация": org, "Период": "2026-11-01T00:00:00", "Счет": "361", "Дт": 100, "Кт": 30},
			{"Организация": org, "Период": "2026-11-01T00:00:00", "Счет": "702", "Дт": 30, "Кт": 150}])

		def sql(query, *args, **kwargs):
			if "Ledger Operation" in query:
				return []
			return [("ORG", "2026-11", "361", "702", "Sales Shipment", "SS-1", 100.0)]

		reconcile._MIRROR_LEDGER.clear()
		with patch("beeone_app.migration.utp.sync.mirror_path", lambda: mirror), \
				patch.object(reconcile, "ledger_organizations", lambda: {"ORG"}), \
				patch.object(reconcile.Refs, "get", lambda self, t, v: {"o-1": "ORG"}.get((v or {}).get("ref"))), \
				patch.object(reconcile.Accounts, "__init__", lambda self, pkg: self.__dict__.update(
					codes={"r361": "361", "r702": "702"}, existing={"361", "702"}, to_parent={})), \
				patch.object(reconcile.frappe.db, "sql", side_effect=sql):
			rows = reconcile.compare_ledger(totals)
		reconcile._MIRROR_LEDGER.clear()
		regular = {r["object"]: r for r in rows if not r["object"].startswith("дзеркало")}
		# без закриття місяця обороти збігаються
		self.assertFalse(any(r["different"] for r in regular.values()))
		self.assertEqual(regular["рахунок 361, оборот Дт"]["onec"], 100)
		mirror_rows = {r["object"]: r for r in rows if r["object"].startswith("дзеркало")}
		self.assertTrue(mirror_rows["дзеркало проводок 1С: рахунок 702, оборот Кт"]["different"])
		self.assertFalse(mirror_rows["дзеркало проводок 1С: рахунок 361, оборот Дт"]["different"])

	def test_no_mirror_of_entries_gives_no_turnovers(self):
		# T-2782: no Хозрасчетный.jsonl (stamp None) on an empty cache raised KeyError 'every'
		reconcile._MIRROR_LEDGER.clear()
		with patch("beeone_app.migration.utp.sync.mirror_path", lambda: tempfile.mkdtemp()):
			every, regular = reconcile._mirror_turnovers(FakeAccounts())
		reconcile._MIRROR_LEDGER.clear()
		self.assertEqual((dict(every), dict(regular)), ({}, {}))
