"""Пакет вивантаження 1С (обробка «ВыгрузкаДанныхДляHiveFirm»): читання JSONL і довідка за посиланнями.

Формат — tools/onec/ВыгрузкаДанныхДляHiveFirm/README.md. Ранні пакети мають base64 з переносами рядків
усередині запису: читач склеює рядки, доки запис не розбирається як JSON.
"""

import json
import os

EMPTY_REF = "00000000-0000-0000-0000-000000000000"

FOLDERS = {
	"Справочник": "catalogs",
	"Документ": "documents",
	"РегистрСведений": "info",
	"РегистрНакопления": "accumulation",
	"РегистрБухгалтерии": "accounting",
	"РегистрРасчета": "calculation",
	"ПланСчетов": "accounts",
	"ПланВидовХарактеристик": "charts",
	"ПланВидовРасчета": "calc_types",
}


def read_jsonl(path):
	if not os.path.exists(path):
		return
	buf = ""
	with open(path, encoding="utf-8-sig") as fh:
		for line in fh:
			line = line.rstrip("\r\n")
			buf = buf + line if buf else line
			if not buf.strip():
				buf = ""
				continue
			if buf[-1] != "}":
				continue
			try:
				rec = json.loads(buf)
			except json.JSONDecodeError:
				continue
			buf = ""
			yield rec


def is_ref(v):
	return isinstance(v, dict) and "ref" in v


def empty(v):
	if v is None or v == "" or v == [] or v == "0001-01-01T00:00:00":
		return True
	if isinstance(v, dict):
		if "ref" in v:
			return v["ref"] == EMPTY_REF
		if "value" in v:
			return v["value"] == ""
	return False


def enum(v):
	"""Ім'я значення перерахування або ''."""
	return v.get("value", "") if isinstance(v, dict) else ""


def key(v):
	"""(тип, guid) посилання або None."""
	if not is_ref(v) or v["ref"] == EMPTY_REF:
		return None
	return (v["type"], v["ref"])


class Package:
	def __init__(self, path):
		self.path = path
		self._cache = {}

	def file(self, full_name):
		kind, name = full_name.split(".", 1)
		return os.path.join(self.path, FOLDERS[kind], name + ".jsonl")

	def records(self, full_name):
		return read_jsonl(self.file(full_name))

	def all(self, full_name):
		"""Усі записи об'єкта (кешуються; лише для невеликих довідників і регістрів)."""
		if full_name not in self._cache:
			self._cache[full_name] = list(self.records(full_name))
		return self._cache[full_name]

	def by_ref(self, full_name):
		k = ("by_ref", full_name)
		if k not in self._cache:
			self._cache[k] = {r["Ссылка"]["ref"]: r for r in self.all(full_name)}
		return self._cache[k]

	def get(self, v):
		"""Запис довідника за посиланням {type, ref} або None."""
		k = key(v)
		if not k:
			return None
		return self.by_ref(k[0]).get(k[1])

	def constant(self, name):
		for r in read_jsonl(os.path.join(self.path, "constants.jsonl")):
			if r["_type"] == "Константа." + name:
				return r["value"]
		return None
