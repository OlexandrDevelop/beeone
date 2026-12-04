# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Звіт «Перевірка даних 1С» (docs/інтеграції/перевірка-даних-1С.md): сумнівні місця в даних бази 1С УТП, яку BeeOne
отримує обміном (дзеркало `private/onec-mirror`), — що не так і що виправити в 1С. У 1С нічого не змінює."""

import re
from collections import defaultdict

import frappe
from frappe import _

from beeone_app.migration.utp.package import EMPTY_REF, Package, empty, enum

ORDER = "Документ.ЗаказПокупателя"
SALE = "Документ.РеализацияТоваровУслуг"
TAX_REG = "Документ.РегистрацияВходящегоНалоговогоДокумента"
# код перевірки → (назва, що зробити в 1С)
CHECKS = {
	"overshipped": ("Відвантажено більше, ніж замовлено",
		"Виправити кількість у замовленні або в реалізації, або прибрати зв'язок реалізації з замовленням"),
	"not_in_order": ("Товар реалізації не з замовлення", "Додати рядок у замовлення або оформити реалізацію без замовлення"),
	"erpn_date": ("Дата реєстрації в ЄРПН раніше дати ПН", "Перевірити й виправити дати за квитанцією ЄРПН"),
	"iban": ("Рахунок не IBAN", "Виправити номер рахунку (UA і 27 цифр)"),
	"uktzed": ("Код УКТЗЕД неправильної довжини", "Виправити код у класифікаторі УКТЗЕД (2, 4, 6, 8 або 10 цифр)"),
	"duplicate_name": ("Однакові назви в одній групі", "Перейменувати або об'єднати"),
	"duplicate_edrpou": ("Контрагенти з однаковим ЄДРПОУ", "Об'єднати дублі або виправити код"),
	"not_loaded": ("Не перенесено в BeeOne", "Виправити дані в 1С за причиною; після обміну питання зникне"),
}
# облік → прапорець документа 1С
BOOKS = {"management": "ОтражатьВУправленческомУчете", "accounting": "ОтражатьВБухгалтерскомУчете"}
BOOK_TITLES = {"management": "управлінському", "accounting": "бухгалтерському"}
NAMED = (("Справочник.Склады", "Склад"), ("Справочник.Номенклатура", "Номенклатура"), ("Справочник.Контрагенты", "Контрагент"))


def _ref(v):
	return v.get("ref") if isinstance(v, dict) and v.get("ref") and v.get("ref") != EMPTY_REF else None


def _num(v):
	try:
		return float(v or 0)
	except (TypeError, ValueError):
		return 0.0


def _day(v):
	return None if empty(v) else str(v)[:10]


def _qty(v):
	return f"{v:g}"


class Checker:
	def __init__(self, path, date_from=None):
		self.pkg = Package(path)
		self.date_from = str(date_from)[:10] if date_from else None
		self.rows = []
		self._names = {}

	def name(self, full_name, ref):
		if full_name not in self._names:
			self._names[full_name] = {r["Ссылка"]["ref"]: (r.get("Наименование") or "").strip() for r in self.pkg.records(full_name) or []}
		return self._names[full_name].get(ref) or ref or ""

	def add(self, check, obj, day, problem):
		self.rows.append({"check": check, "check_title": _(CHECKS[check][0]), "object": obj, "date": day,
			"problem": problem, "advice": _(CHECKS[check][1])})

	def documents(self, full_name):
		for r in self.pkg.records(full_name) or []:
			if not r.get("Проведен") or r.get("ПометкаУдаления"):
				continue
			if self.date_from and (_day(r.get("Дата")) or "") < self.date_from:
				continue
			yield r

	@staticmethod
	def title(full_name, r):
		return f"{full_name.split('.', 1)[1]} {r.get('Номер') or ''}".strip()

	# -------------------------------------------------- замовлення й реалізації
	def orders(self):
		ordered, docs = {}, {}
		for r in self.pkg.records(ORDER) or []:
			if not r.get("Проведен") or r.get("ПометкаУдаления"):
				continue
			qty = defaultdict(float)
			for row in r.get("Товары") or []:
				qty[(_ref(row.get("Номенклатура")), _ref(row.get("ХарактеристикаНоменклатуры")))] += _num(row.get("Количество"))
			items = {_ref(row.get("Номенклатура")) for table in ("Товары", "Услуги") for row in r.get(table) or []}
			ordered[r["Ссылка"]["ref"]] = (qty, items)
			docs[r["Ссылка"]["ref"]] = r
		# в УТП відвантаження часто оформлюють двома документами — для управлінського (УО) і для бухгалтерського (БМ)
		# обліку; з замовленням кількість звіряється окремо в кожному обліку
		shipped = {kind: defaultdict(lambda: defaultdict(float)) for kind in BOOKS}
		by = {kind: defaultdict(list) for kind in BOOKS}  # облік → замовлення → номери реалізацій
		for r in self.pkg.records(SALE) or []:
			if not r.get("Проведен") or r.get("ПометкаУдаления"):
				continue
			books = [kind for kind, flag in BOOKS.items() if r.get(flag)]
			head = _ref(r.get("Сделка")) if (r.get("Сделка") or {}).get("type") == ORDER else None
			for table in ("Товары", "Услуги"):
				for row in r.get(table) or []:
					order = _ref(row.get("ЗаказПокупателя")) or head
					if not order or order not in ordered:
						continue
					item = _ref(row.get("Номенклатура"))
					if table == "Товары":
						for kind in books:
							shipped[kind][order][(item, _ref(row.get("ХарактеристикаНоменклатуры")))] += _num(row.get("Количество"))
							if r.get("Номер") not in by[kind][order]:
								by[kind][order].append(r.get("Номер"))
					# товар (послуга) управлінської реалізації на підставі замовлення, якого в замовленні немає
					if head == order and item and item not in ordered[order][1] and "management" in books and self._in_period(r):
						self.add("not_in_order", self.title(SALE, r), _day(r.get("Дата")),
							_("«{0}» немає в замовленні {1}").format(self.name("Справочник.Номенклатура", item),
								docs[order].get("Номер") or ""))
		for kind, orders in shipped.items():
			for order, by_item in orders.items():
				r = docs[order]
				if not self._in_period(r):
					continue
				for k, qty in by_item.items():
					want = ordered[order][0].get(k, 0.0)
					if k in ordered[order][0] and qty > want + 1e-6:
						self.add("overshipped", self.title(ORDER, r), _day(r.get("Дата")),
							_("«{0}»: замовлено {1}, відвантажено {2} в {3} обліку (реалізації {4})").format(
								self.name("Справочник.Номенклатура", k[0]), _qty(want), _qty(qty), _(BOOK_TITLES[kind]),
								", ".join(by[kind][order][:5])))

	def _in_period(self, r):
		return not self.date_from or (_day(r.get("Дата")) or "") >= self.date_from

	# -------------------------------------------------- податкові документи
	def erpn(self):
		for r in self.documents(TAX_REG):
			reg, issued = _day(r.get("ДатаВключенияВЕдиныйРеестрНалоговыхНакладных")), _day(r.get("ДатаВходящегоДокумента"))
			if reg and issued and reg < issued:
				self.add("erpn_date", self.title(TAX_REG, r), _day(r.get("Дата")),
					_("ПН {0} від {1}, у ЄРПН — {2}").format(r.get("НомерВходящегоДокумента") or "", issued, reg))

	# -------------------------------------------------- довідники
	def ibans(self):
		from beeone_app.core.localization import validate_iban

		for r in self.pkg.records("Справочник.БанковскиеСчета") or []:
			if r.get("ПометкаУдаления") or not empty(r.get("ДатаЗакрытия")):
				continue
			number = (r.get("НомерСчета") or "").strip()
			try:
				validate_iban(number)
				if number != number.replace(" ", "").upper():
					raise ValueError
			except Exception:
				frappe.local.message_log = []
				self.add("iban", f"БанковскиеСчета {r.get('Код') or ''} {(r.get('Наименование') or '').strip()}".strip(), None,
					_("Номер «{0}»").format(number))

	def uktzed(self):
		for r in self.pkg.records("Справочник.КлассификаторУКТВЭД") or []:
			if r.get("ПометкаУдаления") or r.get("ЭтоГруппа"):
				continue
			code = re.sub(r"\s", "", str(r.get("Код") or ""))
			if code and not (code.isdigit() and len(code) in (2, 4, 6, 8, 10)):
				self.add("uktzed", f"КлассификаторУКТВЭД {code}", None,
					_("Код «{0}» ({1})").format(str(r.get("Код") or "").strip(), (r.get("Наименование") or "").strip()[:80]))

	def duplicates(self):
		for full_name, label in NAMED:
			groups = defaultdict(list)
			for r in self.pkg.records(full_name) or []:
				if r.get("ПометкаУдаления") or r.get("Предопределенный"):
					continue
				title = " ".join((r.get("Наименование") or "").split()).lower()
				if title:
					groups[(_ref(r.get("Родитель")), title)].append(r)
			for (parent, _title), same in groups.items():
				if len(same) < 2:
					continue
				kinds = ", ".join(_("група") if r.get("ЭтоГруппа") else _("елемент") for r in same)
				where = self.name(full_name, parent) if parent else _("корінь")
				self.add("duplicate_name", f"{full_name.split('.', 1)[1]} «{(same[0].get('Наименование') or '').strip()}»", None,
					_("{0} рази в групі «{1}» ({2}); коди: {3}").format(len(same), where, kinds,
						", ".join(str(r.get("Код") or "").strip() for r in same)))
		codes = defaultdict(list)
		for r in self.pkg.records("Справочник.Контрагенты") or []:
			if r.get("ПометкаУдаления") or r.get("ЭтоГруппа"):
				continue
			code = re.sub(r"\D", "", str(r.get("КодПоЕДРПОУ") or ""))
			if len(code) >= 8:
				codes[code].append(r)
		for code, same in codes.items():
			if len(same) > 1:
				self.add("duplicate_edrpou", f"Контрагенты {code}", None,
					"; ".join(f"{(r.get('Наименование') or '').strip()} ({str(r.get('Код') or '').strip()})" for r in same))

	def not_loaded(self):
		for name, title, message in frappe.db.sql(
			"""select name, onec_title, message from "tabOneC Sync Issue" where state = 'open' and kind = 'error'
			and (onec_type like 'Справочник.%%' or coalesce(onec_type, '') = '') order by creation"""):
			text = re.sub(r"<[^>]+>", "", message or "")
			found = re.match(r"catalog (\S+) (.*?): (.*)$", text, re.S)
			obj = f"{found.group(1).split('.', 1)[-1]} {found.group(2).strip()}" if found else (title or name)
			self.add("not_loaded", obj.strip(), None, (found.group(3) if found else text).strip()[:300])

	def run(self, checks=None):
		steps = {"overshipped": self.orders, "not_in_order": self.orders, "erpn_date": self.erpn, "iban": self.ibans,
			"uktzed": self.uktzed, "duplicate_name": self.duplicates, "duplicate_edrpou": self.duplicates,
			"not_loaded": self.not_loaded}
		done = set()
		for code in checks or CHECKS:
			step = steps[code]
			if step not in done:
				step()
				done.add(step)
		if checks:
			self.rows = [r for r in self.rows if r["check"] in checks]
		order = list(CHECKS)
		self.rows.sort(key=lambda r: (order.index(r["check"]), r["date"] or "", r["object"]))
		return self.rows


def columns():
	return [
		{"fieldname": "check_title", "label": _("Перевірка"), "fieldtype": "Data", "width": 230},
		{"fieldname": "object", "label": _("Об'єкт 1С"), "fieldtype": "Data", "width": 260},
		{"fieldname": "date", "label": _("Дата"), "fieldtype": "Date", "width": 100},
		{"fieldname": "problem", "label": _("Що не так"), "fieldtype": "Data", "width": 380},
		{"fieldname": "advice", "label": _("Що зробити в 1С"), "fieldtype": "Data", "width": 330},
	]


def execute(filters=None):
	from beeone_app.migration.utp.sync import _check_role, mirror_path

	_check_role()
	filters = frappe._dict(filters or {})
	checks = [filters.check] if filters.get("check") else None
	rows = Checker(mirror_path(), filters.get("documents_since")).run(checks)
	counts = defaultdict(int)
	for r in rows:
		counts[r["check"]] += 1
	summary = [{"label": _(CHECKS[c][0]), "value": counts[c], "indicator": "Red" if counts[c] else "Green", "datatype": "Int"}
		for c in (checks or CHECKS)]
	message = None if rows else _("Сумнівних місць не знайдено")
	return columns(), rows, message, None, summary
