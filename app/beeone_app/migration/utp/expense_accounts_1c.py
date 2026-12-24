"""Рахунки витрат 1С у документах BeeOne (T-2720, docs/бухоблік/рахунки-витрат-1С.md).

1С бере рахунок затрат з документа: «Счет затрат» рядка послуги прибуткової накладної й авансового звіту, «Счет Дт» списання
товарів, «Способ отражения расходов» призначення використання МШП, «Способ отражения в бухучете» працівника (зарплата);
платіж «Прочий расход» — на «Счет учета расчетов с контрагентом». BeeOne має для цього «Рахунок витрат» (`expense_account`)
рядка / документа, а «Інші розрахунки з контрагентами» (`other_settlements`) — рахунок розрахунків (`ledger_account`).

Функції `*_account(...)` використовують мапери перенесення й обміну; `run` — разово для вже перенесених документів (поля
документів, без перепроведення: проводки перенесених документів — з 1С).

	bench --site <site> execute beeone_app.migration.utp.expense_accounts_1c.run --kwargs "{'dry': 1}"
"""

import json

import frappe

from beeone_app.migration.utp.package import read_jsonl
from beeone_app.money import operation_kinds

EXPENSE_CLASSES = ("8", "9")


_CODES = {}


def _codes(path):
	cache = _CODES
	if path not in cache:
		cache[path] = {r["Ссылка"]["ref"]: str(r["Код"]).strip() for r in read_jsonl(f"{path}/accounts/Хозрасчетный.jsonl")}
	return cache[path]


def code(ref, path=None, codes=None):
	"""Код рахунку 1С за посиланням, якщо такий рахунок є в плані рахунків BeeOne."""
	value = (codes if codes is not None else _codes(path)).get((ref or {}).get("ref"))
	return value if value and frappe.db.exists("Ledger Account", value) else None


def settlement_account(r, codes):
	"""Платіж «Прочий расход / приход» 1С з рахунком розрахунків не з класів 8 / 9 — «Інші розрахунки» з цим рахунком."""
	if (r.get("ВидОперации") or {}).get("value") == "ПеречислениеДенежныхСредствПодотчетнику":
		# 1С: Дт 3721 (підзвітна особа) Кт 311
		return next((a for a in ("3721", "372") if frappe.db.exists("Ledger Account", a)), None)
	value = code(r.get("СчетУчетаРасчетовСКонтрагентом"), codes=codes)
	return value if value and not value.startswith(EXPENSE_CLASSES) and not value.startswith(("30", "311", "312", "33")) else None


def _catalog(path, name):
	return {r["Ссылка"]["ref"]: r for r in read_jsonl(f"{path}/catalogs/{name}.jsonl")}


def _set(doctype, name, values, changed, key):
	frappe.db.set_value(doctype, name, values, update_modified=False)
	changed[key] = changed.get(key, 0) + 1


def run(path="/home/frappe/utp-dump", dry=True):
	dry = bool(int(dry)) if isinstance(dry, (str, int)) else bool(dry)
	codes = _codes(path)
	refs = {(t, r): (dt, dn) for t, r, dt, dn in frappe.db.sql("select onec_type, onec_ref, doctype, docname from utp_map")}

	def mapped(onec_type, ref, doctype):
		hit = refs.get((onec_type, ref))
		return hit[1] if hit and hit[0] == doctype else None

	changed = {}
	# прибуткові накладні: рядки «Витрати» (послуги) по порядку — рядки «Услуги» 1С
	for r in read_jsonl(f"{path}/documents/ПоступлениеТоваровУслуг.jsonl"):
		name = mapped("Документ.ПоступлениеТоваровУслуг", r["Ссылка"]["ref"], "Purchase Receipt")
		services = r.get("Услуги") or []
		if not name or not services:
			continue
		rows = frappe.get_all("Purchase Receipt Expense", filters={"parent": name, "parenttype": "Purchase Receipt"},
			fields=["name", "expense_account"], order_by="idx")
		if len(rows) != len(services):
			continue
		for row, src in zip(rows, services):
			value = code(src.get("СчетЗатрат"), codes=codes)
			if value and row.expense_account != value:
				_set("Purchase Receipt Expense", row.name, {"expense_account": value}, changed, "Purchase Receipt Expense")
	# авансові звіти: рядки «Прочее»
	for r in read_jsonl(f"{path}/documents/АвансовыйОтчет.jsonl"):
		name = mapped("Документ.АвансовыйОтчет", r["Ссылка"]["ref"], "Expense Report")
		other = r.get("Прочее") or []
		if not name or not other:
			continue
		rows = frappe.get_all("Expense Report Expense", filters={"parent": name, "parenttype": "Expense Report"},
			fields=["name", "expense_account"], order_by="idx")
		for row, src in zip(rows, other):
			value = code(src.get("СчетЗатрат"), codes=codes)
			if value and row.expense_account != value:
				_set("Expense Report Expense", row.name, {"expense_account": value}, changed, "Expense Report Expense")
	# списання товарів: «Счет Дт»
	for r in read_jsonl(f"{path}/documents/СписаниеТоваров.jsonl"):
		name = mapped("Документ.СписаниеТоваров", r["Ссылка"]["ref"], "Stock Write-off")
		value = code(r.get("СчетДт"), codes=codes)
		if name and value and frappe.db.get_value("Stock Write-off", name, "expense_account") != value:
			_set("Stock Write-off", name, {"expense_account": value}, changed, "Stock Write-off")
	# передача МШП: «Способ отражения расходов» призначення використання першого рядка
	purposes = _catalog(path, "НазначенияИспользования")
	methods = _catalog(path, "СпособыОтраженияРасходовПоАмортизации")
	for r in read_jsonl(f"{path}/documents/ПередачаМалоценкиВЭксплуатацию.jsonl"):
		name = mapped("Документ.ПередачаМалоценкиВЭксплуатацию", r["Ссылка"]["ref"], "Special Wear Issue")
		row = (r.get("МалоценныеАктивы") or [{}])[0]
		purpose = purposes.get((row.get("НазначениеИспользования") or {}).get("ref")) or {}
		method = methods.get((purpose.get("СпособОтраженияРасходов") or {}).get("ref")) or {}
		lines = method.get("Способы") or []
		value = code((lines[0] if lines else {}).get("СчетЗатрат"), codes=codes)
		if name and value and frappe.db.get_value("Special Wear Issue", name, "expense_account") != value:
			_set("Special Wear Issue", name, {"expense_account": value}, changed, "Special Wear Issue")
	# зарплата: «Способ отражения в бухучете» працівника на дату документа → «Счет Дт»
	payroll_methods = _catalog(path, "СпособыОтраженияЗарплатыВРеглУчете")
	history = {}
	for r in read_jsonl(f"{path}/info/РаботникиОрганизаций.jsonl"):
		employee = mapped("Справочник.СотрудникиОрганизаций", (r.get("Сотрудник") or {}).get("ref"), "Employee")
		method = payroll_methods.get((r.get("СпособОтраженияВБухучете") or {}).get("ref")) or {}
		value = code(method.get("СчетДт"), codes=codes)
		if employee and value:
			history.setdefault(employee, []).append((r["Период"][:10], value))
	for employee in history:
		history[employee].sort()

	def employee_account(employee, on):
		found = None
		for since, value in history.get(employee, []):
			if since <= on:
				found = value
		return found

	for table in ("Payroll Accrual Item", "Payroll Accrual Contribution"):
		for row in frappe.db.sql(
			f"""select r.name, r.employee, r.expense_account, p.posting_date from `tab{table}` r
			join `tabPayroll Accrual` p on p.name = r.parent where p.docstatus = 1""", as_dict=True):
			value = employee_account(row.employee, str(row.posting_date)[:10])
			if value and row.expense_account != value:
				_set(table, row.name, {"expense_account": value}, changed, table)
	# платежі «Прочий расход» на рахунок розрахунків
	for onec, doctype in (("ПлатежноеПоручениеИсходящее", "Bank Payment"), ("ПлатежноеПоручениеВходящее", "Bank Receipt")):
		for r in read_jsonl(f"{path}/documents/{onec}.jsonl"):
			name = mapped(f"Документ.{onec}", r["Ссылка"]["ref"], doctype)
			if not name or operation_kinds.base_kind(doctype, frappe.db.get_value(doctype, name, "operation_kind")) != "other":
				continue
			value = settlement_account(r, codes)
			if value:
				counterparty = mapped("Справочник.Контрагенты", (r.get("Контрагент") or {}).get("ref"), "Counterparty")
				person = mapped("Справочник.ФизическиеЛица", (r.get("ФизЛицо") or {}).get("ref"), "Individual")
				counterparty = counterparty or (person and frappe.db.get_value("Individual", person, "counterparty"))
				_set(doctype, name, {"operation_kind": "other_settlements", "ledger_account": value,
					"counterparty": counterparty or frappe.db.get_value(doctype, name, "counterparty")}, changed, doctype)
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print(json.dumps({"changed": changed, "dry": dry}, ensure_ascii=False))
	return changed


# ---------------------------------------------------------------- для маперів (перенесення й обмін)


def ctx_codes(ctx):
	"""{посилання: код} плану рахунків 1С пакета."""
	return {r["Ссылка"]["ref"]: str(r["Код"]).strip() for r in ctx.pkg.all("ПланСчетов.Хозрасчетный")}


def row_account(ctx, row, field="СчетЗатрат"):
	return code(row.get(field), codes=ctx_codes(ctx))


def wear_account(ctx, r):
	"""Передача МШП: «Способ отражения расходов» призначення використання першого рядка."""
	row = (r.get("МалоценныеАктивы") or [{}])[0]
	purpose = ctx.pkg.by_ref("Справочник.НазначенияИспользования").get((row.get("НазначениеИспользования") or {}).get("ref")) or {}
	method = ctx.pkg.by_ref("Справочник.СпособыОтраженияРасходовПоАмортизации").get(
		(purpose.get("СпособОтраженияРасходов") or {}).get("ref")) or {}
	lines = method.get("Способы") or []
	return code((lines[0] if lines else {}).get("СчетЗатрат"), codes=ctx_codes(ctx))


def employee_account(ctx, employee_ref, on):
	"""Рахунок зарплати працівника 1С на дату: «Способ отражения в бухучете» → «Счет Дт»."""
	methods = ctx.pkg.by_ref("Справочник.СпособыОтраженияЗарплатыВРеглУчете")
	found = None
	for r in sorted(ctx.pkg.all("РегистрСведений.РаботникиОрганизаций"), key=lambda x: x["Период"]):
		if (r.get("Сотрудник") or {}).get("ref") == employee_ref and r["Период"][:10] <= str(on)[:10]:
			found = code((methods.get((r.get("СпособОтраженияВБухучете") or {}).get("ref")) or {}).get("СчетДт"), codes=ctx_codes(ctx))
	return found
