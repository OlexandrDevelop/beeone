# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2731: звіт «Перевірка даних 1С» (docs/інтеграції/перевірка-даних-1С.md) на тимчасовому дзеркалі 1С: кожна
перевірка знаходить порушення й не чіпає правильне; відбори; порожнє дзеркало."""

import json
import os
import tempfile

import frappe

from beeone_app.administration.report.onec_data_check import onec_data_check as report
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_iban


def ref(t, r):
	return {"type": t, "ref": r}


ITEM_A, ITEM_B, ITEM_C = (ref("Справочник.Номенклатура", x) for x in ("i-a", "i-b", "i-c"))
ORDER_OK, ORDER_OVER = ref("Документ.ЗаказПокупателя", "o-ok"), ref("Документ.ЗаказПокупателя", "o-over")


class TestOneCDataCheck(BeeOneTestCase):
	def mirror(self, files):
		path = tempfile.mkdtemp()
		for name, records in files.items():
			kind, obj = name.split(".", 1)
			folder = {"Документ": "documents", "Справочник": "catalogs"}[kind]
			os.makedirs(os.path.join(path, folder), exist_ok=True)
			with open(os.path.join(path, folder, obj + ".jsonl"), "w", encoding="utf-8") as fh:
				for r in records:
					fh.write(json.dumps({"_type": name, **r}, ensure_ascii=False) + "\n")
		return path

	def data(self):
		posted = {"Проведен": True, "ПометкаУдаления": False}
		both = {"ОтражатьВУправленческомУчете": True, "ОтражатьВБухгалтерскомУчете": True}
		return {
			"Справочник.Номенклатура": [
				{"Ссылка": ITEM_A, "Наименование": "Штукатурка", "Код": "1"},
				{"Ссылка": ITEM_B, "Наименование": "Грунт", "Код": "2"},
				{"Ссылка": ITEM_C, "Наименование": "Послуги вантажників", "Код": "3"},
				{"Ссылка": ref("Справочник.Номенклатура", "i-d"), "Наименование": "грунт ", "Код": "4"},
			],
			"Документ.ЗаказПокупателя": [
				{"Ссылка": ORDER_OK, "Номер": "З-1", "Дата": "2026-10-01T10:00:00", **posted,
					"Товары": [{"Номенклатура": ITEM_A, "Количество": 10}]},
				{"Ссылка": ORDER_OVER, "Номер": "З-2", "Дата": "2026-10-02T10:00:00", **posted,
					"Товары": [{"Номенклатура": ITEM_B, "Количество": 5}]},
			],
			"Документ.РеализацияТоваровУслуг": [
				{"Ссылка": ref("Документ.РеализацияТоваровУслуг", "s-1"), "Номер": "Р-1", "Дата": "2026-10-03T10:00:00",
					**posted, "ОтражатьВУправленческомУчете": True, "Сделка": ORDER_OK,
					"Товары": [{"Номенклатура": ITEM_A, "Количество": 10}]},
				# те саме відвантаження вдруге — лише для бухгалтерського обліку (у 1С УТП так ведуть два обліки): не перевищення
				{"Ссылка": ref("Документ.РеализацияТоваровУслуг", "s-1b"), "Номер": "Р-1Б", "Дата": "2026-10-03T10:00:00",
					**posted, "ОтражатьВУправленческомУчете": False, "ОтражатьВБухгалтерскомУчете": True, "Сделка": ORDER_OK,
					"Товары": [{"Номенклатура": ITEM_A, "Количество": 10}]},
				{"Ссылка": ref("Документ.РеализацияТоваровУслуг", "s-0"), "Номер": "Р-0", "Дата": "2026-10-03T09:00:00",
					**posted, "ОтражатьВУправленческомУчете": True, "ОтражатьВБухгалтерскомУчете": False, "Сделка": ORDER_OK,
					"Товары": [{"Номенклатура": ITEM_A, "Количество": 0}]},
				{"Ссылка": ref("Документ.РеализацияТоваровУслуг", "s-2"), "Номер": "Р-2", "Дата": "2026-10-04T10:00:00",
					**posted, **both, "Сделка": ORDER_OVER, "Товары": [{"Номенклатура": ITEM_B, "Количество": 5}]},
				{"Ссылка": ref("Документ.РеализацияТоваровУслуг", "s-3"), "Номер": "Р-3", "Дата": "2026-10-05T10:00:00",
					**posted, "ОтражатьВУправленческомУчете": True, "Сделка": ORDER_OVER, "Товары": [{"Номенклатура": ITEM_B, "Количество": 2}],
					"Услуги": [{"Номенклатура": ITEM_C, "Количество": 1}]},
				# не проведена — не враховується
				{"Ссылка": ref("Документ.РеализацияТоваровУслуг", "s-4"), "Номер": "Р-4", "Дата": "2026-10-06T10:00:00",
					"Проведен": False, "Сделка": ORDER_OK, "Товары": [{"Номенклатура": ITEM_A, "Количество": 100}]},
			],
			"Документ.РегистрацияВходящегоНалоговогоДокумента": [
				{"Ссылка": ref("Документ.РегистрацияВходящегоНалоговогоДокумента", "t-1"), "Номер": "ПН-1", **posted,
					"Дата": "2026-10-10T00:00:00", "НомерВходящегоДокумента": "39", "ДатаВходящегоДокумента": "2026-10-09T00:00:00",
					"ДатаВключенияВЕдиныйРеестрНалоговыхНакладных": "2024-03-05T00:00:00"},
				{"Ссылка": ref("Документ.РегистрацияВходящегоНалоговогоДокумента", "t-2"), "Номер": "ПН-2", **posted,
					"Дата": "2026-10-10T00:00:00", "ДатаВходящегоДокумента": "2026-10-09T00:00:00",
					"ДатаВключенияВЕдиныйРеестрНалоговыхНакладных": "2026-10-11T00:00:00"},
			],
			"Справочник.БанковскиеСчета": [
				{"Ссылка": ref("Справочник.БанковскиеСчета", "b-1"), "Код": "40", "Наименование": "Поточний",
					"НомерСчета": "UA UA973510050000026009879148308", "ДатаЗакрытия": "0001-01-01T00:00:00"},
				{"Ссылка": ref("Справочник.БанковскиеСчета", "b-2"), "Код": "41", "Наименование": "Добрий",
					"НомерСчета": make_iban("300001", 26001234567), "ДатаЗакрытия": "0001-01-01T00:00:00"},
			],
			"Справочник.КлассификаторУКТВЭД": [
				{"Ссылка": ref("Справочник.КлассификаторУКТВЭД", "u-1"), "Код": "32860", "Наименование": "32860/"},
				{"Ссылка": ref("Справочник.КлассификаторУКТВЭД", "u-2"), "Код": "3214", "Наименование": "Штукатурка"},
			],
			"Справочник.Контрагенты": [
				{"Ссылка": ref("Справочник.Контрагенты", "c-1"), "Код": "1", "Наименование": "ТОВ Альфа", "КодПоЕДРПОУ": "12345678"},
				{"Ссылка": ref("Справочник.Контрагенты", "c-2"), "Код": "2", "Наименование": "Альфа ТОВ", "КодПоЕДРПОУ": "12345678"},
				{"Ссылка": ref("Справочник.Контрагенты", "c-3"), "Код": "3", "Наименование": "Бета", "КодПоЕДРПОУ": "87654321"},
			],
		}

	def test_every_check(self):
		rows = report.Checker(self.mirror(self.data())).run([c for c in report.CHECKS if c != "not_loaded"])
		found = {}
		for r in rows:
			found.setdefault(r["check"], []).append(r)
		self.assertEqual([r["object"] for r in found["overshipped"]], ["ЗаказПокупателя З-2"])
		self.assertIn("замовлено 5, відвантажено 7 в управлінському обліку", found["overshipped"][0]["problem"])
		self.assertIn("Р-2, Р-3", found["overshipped"][0]["problem"])
		self.assertEqual([r["object"] for r in found["not_in_order"]], ["РеализацияТоваровУслуг Р-3"])
		self.assertIn("Послуги вантажників", found["not_in_order"][0]["problem"])
		self.assertEqual([r["object"] for r in found["erpn_date"]], ["РегистрацияВходящегоНалоговогоДокумента ПН-1"])
		self.assertEqual(len(found["iban"]), 1)
		self.assertIn("UA UA97", found["iban"][0]["problem"])
		self.assertEqual([r["object"] for r in found["uktzed"]], ["КлассификаторУКТВЭД 32860"])
		# «Грунт» і «грунт » — одна назва в корені
		self.assertEqual([r["object"] for r in found["duplicate_name"]], ["Номенклатура «Грунт»"])
		self.assertEqual(len(found["duplicate_edrpou"]), 1)
		self.assertIn("ТОВ Альфа", found["duplicate_edrpou"][0]["problem"])
		self.assertTrue(all(r["advice"] for r in rows))

	def test_filters_and_empty_mirror(self):
		path = self.mirror(self.data())
		rows = report.Checker(path).run(["iban"])
		self.assertEqual({r["check"] for r in rows}, {"iban"})
		# документи з 2026-10-05: лише Р-3 «не з замовлення»; замовлення З-2 (02.10) — поза відбором
		rows = report.Checker(path, "2026-10-05").run(["overshipped", "not_in_order", "erpn_date"])
		self.assertEqual([r["check"] for r in rows], ["not_in_order", "erpn_date"])
		self.assertEqual(report.Checker(tempfile.mkdtemp()).run([c for c in report.CHECKS if c != "not_loaded"]), [])

	def test_not_loaded_from_open_issues(self):
		frappe.get_doc({"doctype": "OneC Sync Issue", "kind": "error", "state": "open", "onec_type": "",
			"onec_title": "", "message": "catalog Справочник.БанковскиеСчета 000000040 Поточний: рахунок X не IBAN — пропущено"
		}).insert(ignore_permissions=True)
		rows = report.Checker(tempfile.mkdtemp()).run(["not_loaded"])
		self.assertIn("БанковскиеСчета 000000040 Поточний", [r["object"] for r in rows])
		self.assertIn("рахунок X не IBAN — пропущено", [r["problem"] for r in rows])
