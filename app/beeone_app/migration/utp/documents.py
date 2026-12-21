"""Документи УТП → документи BeeOne: створення й проведення в хронологічному порядку.

Кожен вид документа УТП має функцію-мапер у реєстрі MAPPERS: `fn(ctx, r) -> list[(doctype, values)]` (один
документ УТП може дати кілька документів BeeOne або жодного). Ім'я документа BeeOne — номер 1С із роком
(`УО000001904-25`), бо в 1С нумерація щороку починається знову.
"""

import time as _time

import frappe
from frappe.utils import cstr, flt

from beeone_app.migration.utp.base import date, empty, enum, num, text, time

MAPPERS = {}

# у межах однієї секунди: спершу замовлення, потім надходження, далі переміщення/реалізації, потім гроші
ORDER = {
	"Документ.ЗаказПоставщику": 1, "Документ.ЗаказПокупателя": 1,
	"Документ.ПоступлениеТоваровУслуг": 2, "Документ.ОприходованиеТоваров": 2, "Документ.ПоступлениеДопРасходов": 3,
	"Документ.ПеремещениеТоваров": 4, "Документ.РеализацияТоваровУслуг": 5, "Документ.СписаниеТоваров": 5,
	"Документ.ВозвратТоваровОтПокупателя": 6,
}


def mapper(onec_type):
	def deco(fn):
		MAPPERS[onec_type] = fn
		return fn
	return deco


# ---------- спільні реквізити ----------

def doc_name(r):
	return f"{text(r.get('Номер'))}-{r['Дата'][2:4]}"


def ledger_flag(r):
	"""«Відображати в бухобліку» за документом 1С: 0 лише за явного ОтражатьВБухгалтерскомУчете = Ложь. Документи 1С без
	цього реквізиту (НалоговаяНакладная, РегистрацияВходящегоНалоговогоДокумента) пишуть проводки — тож 1."""
	return 0 if r.get("ОтражатьВБухгалтерскомУчете") is False else 1


def header(ctx, r, *, warehouse_field="Склад", department=True):
	org = ctx.ref(r.get("Организация"), "Organization") or default_org(ctx)
	vals = {
		"posting_date": date(r["Дата"]), "posting_time": time(r["Дата"]), "organization": org,
		"currency": ctx.ref(r.get("ВалютаДокумента"), "Currency") or "UAH",
		"exchange_rate": num(r.get("КурсВзаиморасчетов")) or 1, "exchange_multiplicity": int(num(r.get("КратностьВзаиморасчетов")) or 1),
		"comment": text(r.get("Комментарий")),
		"reflect_in_ledger": ledger_flag(r),
	}
	if department:
		vals["department"] = ctx.ref(r.get("Подразделение"), "Business Unit") or default_department(ctx)
	if warehouse_field and r.get(warehouse_field) is not None:
		vals["warehouse"] = ctx.ref(r.get(warehouse_field), "Business Unit") or default_warehouse(ctx)
	return vals


def party(ctx, r, vals, kind):
	"""Контрагент і договір; договір УТП може бути не того виду — тоді основний договір потрібного виду."""
	cp = ctx.ref(r.get("Контрагент"), "Counterparty")
	contract = ctx.ref(r.get("ДоговорКонтрагента"), "Counterparty Contract")
	if contract:
		c_kind, c_cp, c_org = frappe.db.get_value("Counterparty Contract", contract, ["contract_kind", "counterparty", "organization"])
		if c_cp != cp or (kind and c_kind != kind) or c_org != vals["organization"]:
			contract = None
	if not contract and cp:
		contract = service_contract(ctx, cp, vals["organization"], kind)
	vals["counterparty"] = cp
	vals["contract"] = contract
	return vals


def service_contract(ctx, counterparty, organization, kind):
	"""Договір потрібного виду для контрагента: наявний або «Основний договір (перенесення з 1С)»."""
	kind = kind or "other"
	cache = ctx.__dict__.setdefault("_contracts", {})
	k = (counterparty, organization, kind)
	if k in cache:
		return cache[k]
	name = frappe.db.get_value("Counterparty Contract", {"counterparty": counterparty, "organization": organization,
		"contract_kind": kind}, "name", order_by="creation")
	if not name:
		doc = frappe.get_doc({"doctype": "Counterparty Contract", "contract_name": "Основний договір (з 1С)",
			"counterparty": counterparty, "organization": organization, "contract_kind": kind, "contract_date": "2025-01-01",
			"settlement_currency": "UAH", "settlement_mode": "by_contract"})
		cp = frappe.get_doc("Counterparty", counterparty)
		if kind == "with_customer" and not cp.is_customer:
			frappe.db.set_value("Counterparty", counterparty, "is_customer", 1)
		if kind == "with_supplier" and not cp.is_supplier:
			frappe.db.set_value("Counterparty", counterparty, "is_supplier", 1)
		doc.insert(ignore_permissions=True)
		name = doc.name
	cache[k] = name
	return name


def vat_fields(ctx, r):
	taxable = bool(r.get("УчитыватьНДС", True))
	return {"amount_includes_vat": int(bool(r.get("СуммаВключаетНДС"))), "vat_taxation": "taxable" if taxable else "not_taxable"}


def uom(ctx, item, unit_ref):
	"""(uom_doctype, uom, conversion_factor) для одиниці УТП (ЕдиницыИзмерения)."""
	hit = ctx.map.target(unit_ref) if not empty(unit_ref) else None
	if hit and hit[0] == "Item UOM":
		return "Item UOM", hit[1], flt(frappe.db.get_value("Item UOM", hit[1], "conversion_factor")) or 1
	stock_uom = frappe.db.get_value("Item", item, "stock_uom")
	return "UOM", (hit[1] if hit else None) or stock_uom, 1


def item_row(ctx, row, *, price_field="Цена", with_vat=True, includes_vat=True, with_discount=False):
	item = ctx.ref(row.get("Номенклатура"), "Item")
	if not item:
		raise ValueError(f"рядок {row.get('НомерСтроки')}: номенклатура не завантажена")
	uom_dt, uom_name, factor = uom(ctx, item, row.get("ЕдиницаИзмерения"))
	qty = num(row.get("Количество")) or 1
	vals = {"item": item, "qty": qty, "uom_doctype": uom_dt, "uom": uom_name, "conversion_factor": factor,
		"price": num(row.get(price_field)), "amount": num(row.get("Сумма"))}
	if not vals["price"] and qty:
		vals["price"] = round(vals["amount"] / qty, 2)
	if with_discount:
		# сума 1С ≠ ціна × кількість (ручна знижка або округлення ціни): різниця — знижкою рядка, щоб суми
		# документа збіглися з 1С; якщо сума більша — ціну округлено вгору до копійки
		gross = round(vals["price"] * qty, 2)
		if gross < vals["amount"] - 0.005:
			import math

			vals["price"] = math.ceil(vals["amount"] / qty * 100) / 100
			gross = round(vals["price"] * qty, 2)
		diff = round(gross - vals["amount"], 2)
		if diff > 0:
			vals["discount_amount"] = diff
	if with_vat:
		from beeone_app.migration.utp.catalogs import vat_rate

		vals["vat_rate"] = vat_rate(ctx, row.get("СтавкаНДС") if not empty(row.get("СтавкаНДС")) else "БезНДС")
		vals["vat_amount"] = num(row.get("СуммаНДС"))
		vals["total"] = vals["amount"] if includes_vat else vals["amount"] + vals["vat_amount"]
	return vals


def places_fields(ctx, row, vals):
	"""УТП: КоличествоМест рядка → `places_qty`, ЕдиницаИзмеренияМест → `places_uom` (T-3062). Одиниця — упаковка номенклатури
	(Item UOM): з рядка 1С, а за її відсутності — `places_uom` номенклатури; без одиниці або кількості поля лишаються порожніми.
	Лише для рядків запасів (Надходження, Відвантаження): в інших таблицях цих полів немає."""
	from beeone_app.migration.utp.catalogs import item_packing

	qty = num(row.get("КоличествоМест"))
	if not qty:
		return
	unit = item_packing(ctx, row.get("ЕдиницаИзмеренияМест"), vals["item"]) or frappe.db.get_value("Item", vals["item"], "places_uom")
	if unit:
		vals["places_uom"] = unit
		vals["places_qty"] = qty


def default_org(ctx):
	return frappe.db.get_single_value("BeeOne Settings", "default_organization") or frappe.db.get_value("Organization", {}, "name")


def default_department(ctx):
	return frappe.db.get_single_value("BeeOne Settings", "default_department") or \
		frappe.db.get_value("Business Unit", {"unit_type": "department", "is_group": 0}, "name")


def default_warehouse(ctx):
	return frappe.db.get_single_value("BeeOne Settings", "default_warehouse") or \
		frappe.db.get_value("Business Unit", {"unit_type": "warehouse", "is_group": 0}, "name")


def business_line(ctx):
	return frappe.db.get_single_value("BeeOne Settings", "default_business_line")


# ---------- прогін ----------

def iter_documents(ctx, only=None, since=None, until=None):
	"""Усі документи всіх видів з мапером, у порядку дати (і ORDER у межах секунди)."""
	heads = []
	for onec_type in MAPPERS:
		if only and onec_type.split(".", 1)[1] not in only:
			continue
		for r in ctx.pkg.records(onec_type):
			if r.get("ПометкаУдаления"):
				continue
			d = r.get("Дата") or ""
			if (since and d < since) or (until and d > until):
				continue
			heads.append((d, ORDER.get(onec_type, 9), onec_type, r["Ссылка"]["ref"]))
	heads.sort()
	# записи читаються повторно за типом, щоб не тримати в пам'яті табличні частини всіх документів
	by_type = {}
	for _d, _o, t, ref in heads:
		by_type.setdefault(t, set()).add(ref)
	cache = {}
	for t, refs in by_type.items():
		cache[t] = {r["Ссылка"]["ref"]: r for r in ctx.pkg.records(t) if r["Ссылка"]["ref"] in refs}
	for _d, _o, t, ref in heads:
		yield t, cache[t][ref]


def load(ctx, only=None, limit=None, dry=False, since=None, until=None):
	frappe.flags.in_migration_utp = True
	# добовий ліміт готівки з контрагентом (50 000 грн) — перевірка нових операцій; історія 1С переноситься як є
	from beeone_app.money import cash_limits

	cash_limits.check_counterparty_daily_limit = lambda *args, **kwargs: None
	n = 0
	t0 = _time.time()
	for onec_type, r in iter_documents(ctx, only, since, until):
		if limit and n >= limit:
			break
		n += 1
		label = f"{onec_type} {r.get('Номер')} {r.get('Дата')}"
		if dry:
			frappe.db.savepoint("utp_doc")
		try:
			for doctype, values in MAPPERS[onec_type](ctx, r) or []:
				save(ctx, r, doctype, values, submit=bool(r.get("Проведен")))
			ctx.count(onec_type)
			if not dry:
				frappe.db.commit()
		except Exception as e:
			if dry:
				frappe.db.rollback(save_point="utp_doc")
			else:
				frappe.db.rollback()
			msg = f"{type(e).__name__}: {e}"
			if len(cstr(e)) < 40:
				import traceback

				msg += " | " + " <- ".join(f"{f.filename.split('/apps/')[-1]}:{f.lineno}" for f in traceback.extract_tb(e.__traceback__)[-3:])
			ctx.log("doc", label, msg)
		if n % 200 == 0:
			print(f"{n} docs, {_time.time() - t0:.0f}s, errors {len(ctx.errors)}", flush=True)
	if dry:
		frappe.db.rollback()


def apply_ledger_flags(ctx):
	"""«Відображати в бухобліку» перенесених документів = ОтражатьВБухгалтерскомУчете 1С (без перепроведення)."""
	n = 0
	for onec_type in MAPPERS:
		for r in ctx.pkg.records(onec_type):
			flag = ledger_flag(r)
			for (t, ref), (doctype, name) in [((r["_type"], r["Ссылка"]["ref"]), ctx.map.data.get((r["_type"], r["Ссылка"]["ref"]), (None, None)))]:
				if doctype and frappe.get_meta(doctype).has_field("reflect_in_ledger"):
					frappe.db.set_value(doctype, name, "reflect_in_ledger", flag, update_modified=False)
					n += 1
	frappe.db.commit()
	ctx.count("ledger_flags", n)


def save(ctx, r, doctype, values, submit):
	children = {k: v for k, v in values.items() if isinstance(v, list)}
	head = {k: v for k, v in values.items() if not isinstance(v, list)}
	name = head.pop("__name", None) or doc_name(r)
	src = {"type": r["_type"], "ref": r["Ссылка"]["ref"] + ("" if not head.get("__suffix") else head["__suffix"])}
	head.pop("__suffix", None)
	after = head.pop("__after", None)  # поля, що ставляться вже після проведення (статуси)
	existing = ctx.map.get(src, doctype)
	if existing and frappe.db.exists(doctype, existing):
		return existing  # повторний запуск: документ уже перенесено
	from beeone_app.migration.utp import management

	if frappe.get_meta(doctype).has_field("number"):
		head.setdefault("number", text(r.get("Номер")) or None)  # T-2739: номер точно як у 1С, без року й суфіксів
	if management.has_flag(doctype):
		# «Відображати в управлінському обліку» — до проведення: документ без управлінського обліку пише лише ПДВ і проводки
		head.setdefault("reflect_in_management", management.flag(r))
	if frappe.get_meta(doctype).has_field("reflect_in_ledger"):
		# get_doc(dict) не ставить типових значень: без прапорця документ (ПН, переміщення коштів) проводився без проводок
		head.setdefault("reflect_in_ledger", ledger_flag(r))
	doc = frappe.get_doc({"doctype": doctype, **head})
	for field, rows in children.items():
		doc.set(field, rows)
	if frappe.db.exists(doctype, name):
		from beeone_app.migration.utp.base import unique_name

		name = unique_name(doctype, name)
	doc.flags.ignore_permissions = True
	doc.insert(set_name=name)
	if submit and doc.meta.is_submittable:
		doc.submit()
	if after:
		frappe.db.set_value(doctype, doc.name, after, update_modified=False)
	ctx.map.set(src, doctype, doc.name)
	return doc.name


# мапери видів документів
from beeone_app.migration.utp import doc_money, doc_payroll, doc_purchases, doc_sales, doc_stock, doc_vat  # noqa: E402,F401
