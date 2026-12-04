# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Обмін з 1С (docs/інтеграції/обмін-з-1С.md, «Як це працює», п. 5; «Пакет змін»): пакет змін накладається на дзеркало —
записи пакета замінюють записи з тим самим посиланням, видалені зникають, нові додаються; регістр відомостей пакета
замінює свій файл; рухи регістра накопичення замінюються лише для реєстраторів змінених документів; злиття переписує
дзеркало."""

import json
import os
import tempfile
import unittest

from beeone_app.migration.utp.package import read_jsonl
from beeone_app.migration.utp.sync import OverlayPackage

CP = "Справочник.Контрагенты"
DOC = "Документ.РасходныйКассовыйОрдер"


def ref(t, r):
	return {"type": t, "ref": r}


def write(base, folder, name, rows):
	os.makedirs(os.path.join(base, folder), exist_ok=True)
	with open(os.path.join(base, folder, name + ".jsonl"), "w", encoding="utf-8-sig") as fh:
		for row in rows:
			fh.write(json.dumps(row, ensure_ascii=False) + "\r\n")


class TestOverlayPackage(unittest.TestCase):
	def setUp(self):
		self.mirror = tempfile.mkdtemp()
		self.delta = tempfile.mkdtemp()
		write(self.mirror, "catalogs", "Контрагенты", [
			{"_type": CP, "Ссылка": ref(CP, "a"), "Наименование": "А"},
			{"_type": CP, "Ссылка": ref(CP, "b"), "Наименование": "Б"},
			{"_type": CP, "Ссылка": ref(CP, "c"), "Наименование": "В"},
		])
		write(self.mirror, "documents", "РасходныйКассовыйОрдер", [{"_type": DOC, "Ссылка": ref(DOC, "d1"), "Номер": "1"}])
		write(self.mirror, "info", "КодыОрганизации", [{"Организация": "старе"}])
		write(self.mirror, "accumulation", "ВзаиморасчетыСКонтрагентами", [
			{"Регистратор": ref(DOC, "d1"), "Сумма": 10}, {"Регистратор": ref(DOC, "d2"), "Сумма": 20}])
		write(self.delta, "catalogs", "Контрагенты", [
			{"_type": CP, "Ссылка": ref(CP, "b"), "Наименование": "Б нове"},
			{"_type": CP, "Ссылка": ref(CP, "n"), "Наименование": "Новий"},
		])
		write(self.delta, "documents", "РасходныйКассовыйОрдер", [{"_type": DOC, "Ссылка": ref(DOC, "d1"), "Номер": "1-змінено"}])
		write(self.delta, "info", "КодыОрганизации", [{"Организация": "нове"}])
		write(self.delta, "accumulation", "ВзаиморасчетыСКонтрагентами", [{"Регистратор": ref(DOC, "d1"), "Сумма": 15}])
		self.pkg = OverlayPackage(self.mirror, self.delta, {"deleted": {CP: ["c"]}})

	def test_reference_records(self):
		rows = {r["Ссылка"]["ref"]: r["Наименование"] for r in self.pkg.records(CP)}
		self.assertEqual(rows, {"a": "А", "b": "Б нове", "n": "Новий"})

	def test_lookup_by_reference_sees_unchanged_mirror(self):
		self.assertEqual(self.pkg.get(ref(CP, "a"))["Наименование"], "А")
		self.assertIsNone(self.pkg.get(ref(CP, "c")))

	def test_registers(self):
		self.assertEqual([r["Организация"] for r in self.pkg.records("РегистрСведений.КодыОрганизации")], ["нове"])
		moves = sorted((r["Регистратор"]["ref"], r["Сумма"]) for r in self.pkg.records("РегистрНакопления.ВзаиморасчетыСКонтрагентами"))
		self.assertEqual(moves, [("d1", 15), ("d2", 20)])

	def test_merge_rewrites_the_mirror(self):
		self.pkg.merge()
		names = {r["Ссылка"]["ref"]: r["Наименование"] for r in read_jsonl(os.path.join(self.mirror, "catalogs", "Контрагенты.jsonl"))}
		self.assertEqual(names, {"a": "А", "b": "Б нове", "n": "Новий"})
		docs = [r["Номер"] for r in read_jsonl(os.path.join(self.mirror, "documents", "РасходныйКассовыйОрдер.jsonl"))]
		self.assertEqual(docs, ["1-змінено"])
		self.assertFalse(any(f.endswith(".tmp") for f in os.listdir(os.path.join(self.mirror, "catalogs"))))


if __name__ == "__main__":
	unittest.main()
