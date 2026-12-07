"""Кадри й майно: фізичні особи, посади, працівники, основні засоби (довідники).

Кадрові й зарплатні документи переносить migration.utp.payroll (T-2543) сумами 1С,
без повторних бухгалтерських проводок; звірка й початкові відпустки — payroll_history (T-2589).
Документи ОЗ переносяться окремими завантажувачами.
"""

import frappe

from beeone_app.migration.utp.base import date, empty, enum, num, safe_code, text, upsert
from beeone_app.migration.utp.catalogs import each, short_code


def _gender(person, fio):
	g = enum(person.get("Пол"))
	if g == "Мужской":
		return "male"
	if g == "Женский":
		return "female"
	middle = (fio.get("middle") or "").lower()
	return "female" if middle.endswith(("вна", "ична")) else "male"


def individuals(ctx):
	fio = {}
	for r in ctx.pkg.records("РегистрСведений.ФИОФизЛиц"):
		fio[r["ФизЛицо"]["ref"]] = {"last": text(r.get("Фамилия")), "first": text(r.get("Имя")), "middle": text(r.get("Отчество"))}

	def one(r):
		f = fio.get(r["Ссылка"]["ref"])
		if not f:
			parts = text(r["Наименование"]).split()
			f = {"last": parts[0] if parts else "—", "first": parts[1] if len(parts) > 1 else "—",
				"middle": " ".join(parts[2:])}
		tax_id = safe_code(r.get("КодПоДРФО")) or None
		same = frappe.db.get_value("Individual", {"tax_id": tax_id}, "name") if tax_id else None
		if same and not ctx.map.get(r["Ссылка"]):
			ctx.map.set(r["Ссылка"], "Individual", same)  # дубль фізособи в 1С (той самий РНОКПП)
			return
		birth = date(r.get("ДатаРождения"))
		notes = []
		if not birth or birth > "2012-01-01":
			notes.append(f"Дата народження в 1С: {birth or 'не заповнена'}")
			birth = "1900-01-01"
		if not tax_id:
			notes.append("РНОКПП у 1С не заповнено")
		vals = {"last_name": f["last"] or "—", "first_name": f["first"] or "—", "middle_name": f["middle"] or None,
			"full_name": text(r["Наименование"], 140), "birth_date": birth, "gender": _gender(r, f),
			"tax_id": tax_id, "tax_id_refusal": int(not tax_id), "deletion_mark": 0, "comment": "; ".join(notes) or None}
		upsert(ctx, r["Ссылка"], "Individual", vals)
	each(ctx, "Справочник.ФизическиеЛица", one, groups_first=False)


def positions(ctx):
	def one(r):
		upsert(ctx, r["Ссылка"], "Position", {"code": short_code(ctx, r, "Position", ""), "title": text(r["Наименование"], 140),
			"kp_code": text(r.get("КодКП"), 20) or None, "deletion_mark": 0}, name=None)
	each(ctx, "Справочник.Должности", one, groups_first=False)


def employees(ctx):
	history = {}
	for r in ctx.pkg.records("РегистрСведений.РаботникиОрганизаций"):
		history.setdefault(r["Сотрудник"]["ref"], []).append(r)

	def one(r):
		rows = sorted(history.get(r["Ссылка"]["ref"], []), key=lambda x: x["Период"])
		hired = next((x for x in rows if enum(x.get("ПричинаИзмененияСостояния")) == "ПриемНаРаботу"), None)
		fired = next((x for x in reversed(rows) if enum(x.get("ПричинаИзмененияСостояния")) == "Увольнение"), None)
		last = next((x for x in reversed(rows) if not empty(x.get("Должность"))), {})
		vals = {"employee_number": safe_code(r["Код"])[-9:], "title": text(r["Наименование"], 140),
			"individual": ctx.ref(r.get("Физлицо"), "Individual"), "organization": ctx.ref(r.get("Организация"), "Organization"),
			"employment_type": "part_time" if enum(r.get("ВидЗанятости")) == "Совместительство" else
				("civil_contract" if enum(r.get("ВидДоговора")) != "ТрудовойДоговор" else "main"),
			"department": ctx.ref(last.get("ПодразделениеОрганизации"), "Business Unit"),
			"position": ctx.ref(last.get("Должность"), "Position"),
			"hire_date": date((hired or {}).get("Период")), "dismissal_date": date((fired or {}).get("Период")),
			"state": "dismissed" if fired else ("working" if hired else "not_hired"), "payout_method": "cash", "deletion_mark": 0}
		upsert(ctx, r["Ссылка"], "Employee", vals)
	each(ctx, "Справочник.СотрудникиОрганизаций", one, groups_first=False)


def fixed_assets(ctx):
	initial = {r["ОсновноеСредство"]["ref"]: r for r in ctx.pkg.records("РегистрСведений.ПервоначальныеСведенияОС")}
	params = {r["ОсновноеСредство"]["ref"]: r for r in ctx.pkg.records("РегистрСведений.ПараметрыАмортизацииОС")}
	# T-2722: група ОЗ — за рахунком 1С («Счета бухгалтерского учета ОС», останній запис), інакше наявна або «Машини»
	from beeone_app.migration.utp import assets_1c, expense_accounts_1c

	codes = expense_accounts_1c.ctx_codes(ctx)
	groups = {}
	for x in sorted(ctx.pkg.records("РегистрСведений.СчетаБухгалтерскогоУчетаОС"), key=lambda x: x.get("Период") or ""):
		group = assets_1c.group_of(expense_accounts_1c.code(x.get("СчетУчета"), codes=codes))
		if group:
			groups[(x.get("ОсновноеСредство") or {}).get("ref")] = group

	def one(r):
		if r.get("Предопределенный"):
			return
		i, p = initial.get(r["Ссылка"]["ref"], {}), params.get(r["Ссылка"]["ref"], {})
		title = text(r["Наименование"], 120)
		if frappe.db.exists("Fixed Asset", {"title": title, "name": ["!=", ctx.map.get(r["Ссылка"]) or ""]}):
			title = f"{title} ({safe_code(r['Код'])})"  # однакові назви кількох одиниць ОЗ у 1С
		vals = {"code": short_code(ctx, r, "Fixed Asset", "ОЗ"), "title": title,
			"is_group": int(bool(r.get("ЭтоГруппа"))), "parent_asset": ctx.ref(r.get("Родитель"), "Fixed Asset"),
			"full_name": text(r.get("НаименованиеПолное"), 140), "inventory_number": text(r.get("ИнвентарныйНомер"), 140) or None,
			"serial_number": text(r.get("ЗаводскойНомер"), 140) or None, "manufacturer": text(r.get("Изготовитель"), 140) or None,
			"deletion_mark": 0}
		if not r.get("ЭтоГруппа"):
			existing = ctx.map.get(r["Ссылка"])
			group = groups.get(r["Ссылка"]["ref"]) or (existing and frappe.db.get_value("Fixed Asset", existing, "asset_group")) or "machinery"
			vals.update({"asset_group": group, "depreciation_method": "straight_line",
				"useful_life_months": int(num(p.get("СрокПолезногоИспользования")) or num(p.get("СрокИспользованияДляВычисленияАмортизации"))) or 60,
				"asset_state": "in_use" if i else "not_accepted",
				"comment": f"Первісна вартість у 1С: {num(i.get('ПервоначальнаяСтоимость')):.2f} грн, введено {date(i.get('Период'))}" if i else None})
		upsert(ctx, r["Ссылка"], "Fixed Asset", vals, name=vals["code"])
	each(ctx, "Справочник.ОсновныеСредства", one)


LOADERS = [individuals, positions, employees, fixed_assets]


# ---------- документи зарплати ----------

def _documents():
	from beeone_app.migration.utp import documents

	return documents


@_documents().mapper("Документ.ЗарплатаКВыплатеОрганизаций")
def payroll_statement(ctx, r):
	"""Відомість на виплату зарплати 1С → «Відомість на виплату». Рухів у 1С документ не мав (виплату проводили платіжні
	документи); стан — «Виплачено», якщо всі рядки 1С мають «ВыплаченностьЗарплаты» = Выплачено. Рядки 1С з різними
	способами виплати (через банк / через касу) дають окремі відомості: у BeeOne спосіб — один на відомість."""
	org = ctx.ref(r.get("Организация"), "Organization")
	groups = {}
	for row in r.get("РаботникиОрганизации") or []:
		employee = ctx.ref(row.get("Сотрудник"), "Employee")
		if not employee:
			raise ValueError(f"рядок {row.get('НомерСтроки')}: працівника не перенесено")
		method = "card" if enum(row.get("СпособВыплаты")) == "ЧерезБанк" else "cash"
		paid = enum(row.get("ВыплаченностьЗарплаты")) == "Выплачено"
		groups.setdefault(method, []).append((employee, num(row.get("Сумма")), paid))
	period = date(r.get("ПериодРегистрации")) or date(r["Дата"])
	if not groups:
		# «Перечисление взносов ФОТ»: the ЄСВ of the month in one amount, without employees → «Перерахування внесків (ЄСВ)»
		amount = sum(num(x.get("Результат")) for x in r.get("ВзносыФОТ") or []) + sum(num(x.get("Результат")) for x in r.get("Взносы") or [])
		if not amount:
			return []
		account = frappe.db.get_value("Bank Account", {"owner_doctype": "Organization", "owner": org, "is_closed": 0}, "name", order_by="creation")
		return [("Payroll Statement", {
			"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org, "pay_period": period,
			"statement_kind": "contributions", "contributions_amount": amount, "payout_method": "card",
			"cash_account_type": "Bank Account", "cash_account": account,
			"comment": text(r.get("Комментарий")) or f"З 1С: Перечисление взносов ФОТ № {text(r.get('Номер'))}",
			"__after": {"state": "paid", "paid_amount": amount}})]
	accrual = frappe.db.get_value("Payroll Accrual", {"organization": org, "pay_period": period, "docstatus": 1}, "name")
	out = []
	for n, (method, rows) in enumerate(sorted(groups.items())):
		if method == "card":
			account_type, account = "Bank Account", frappe.db.get_value(
				"Bank Account", {"owner_doctype": "Organization", "owner": org, "is_closed": 0}, "name", order_by="creation")
		else:
			account_type, account = "Cash Box", frappe.db.get_value("Cash Box", {"organization": org}, "name", order_by="creation")
		paid_all = all(paid for _e, _a, paid in rows)
		total = sum(amount for _e, amount, _p in rows)
		vals = {
			"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org, "pay_period": period,
			"payout_method": method, "cash_account_type": account_type, "cash_account": account,
			"department": ctx.ref(r.get("ПодразделениеОрганизации"), "Business Unit"), "payroll_accrual": accrual,
			"comment": text(r.get("Комментарий")) or f"З 1С: Зарплата к выплате № {text(r.get('Номер'))}",
			"statement_kind": "wages", "employees": [{"employee": e, "amount": a, "paid": a if p else 0} for e, a, p in rows],
			"__after": {"state": "paid" if paid_all else "approved", "paid_amount": total if paid_all else 0},
		}
		if n:
			vals["__suffix"] = f":{method}"
			vals["__name"] = f"{text(r.get('Номер'))}-{r['Дата'][2:4]}-{method}"
		out.append(("Payroll Statement", vals))
	return out


# коди видів часу 1С (КлассификаторИспользованияРабочегоВремени, «р (01)») → позначка табеля BeeOne
def _mark(ctx, ref):
	rec = ctx.get(ref) if not empty(ref) else None
	if not rec:
		return None
	name = text(rec.get("Наименование"))
	if name.lower().startswith("выходн"):
		return "day_off"
	import re

	found = re.search(r"\((\d+)\)", name)
	code = int(found.group(1)) if found else None
	if code is None:
		return "absent"
	if code <= 6:
		return "worked"
	if code == 7:
		return "business_trip"
	if 8 <= code <= 19:
		return "vacation"
	if code == 26:
		return "sick"
	return "absent"


def _employees_department(days):
	"""Табель 1С без підрозділу (табель усієї організації): підрозділ, де працювала більшість його працівників."""
	from collections import Counter

	from beeone_app.payroll.employee_history import state_on

	found = Counter()
	for employee in {d["employee"] for d in days}:
		worked = sorted(d["work_date"] for d in days if d["employee"] == employee)
		state = state_on(employee, worked[0]) if worked else None
		if state and state.get("department"):
			found[state["department"]] += 1
	return found.most_common(1)[0][0] if found else None


@_documents().mapper("Документ.ТабельУчетаРабочегоВремениОрганизации")
def timesheet(ctx, r):
	"""Табель обліку робочого часу 1С (по днях) → «Табель»: рядок на працівника й день з першим видом часу і годинами;
	другий-четвертий види часу додають години понаднормових, якщо це робота."""
	from frappe.utils import add_days

	docs = _documents()
	org = ctx.ref(r.get("Организация"), "Organization")
	period = date(r.get("ПериодРегистрации")) or date(r["Дата"])[:8] + "01"
	days = []
	for row in r.get("ОтработанноеВремя") or []:
		employee = ctx.ref(row.get("Сотрудник"), "Employee")
		if not employee:
			raise ValueError(f"рядок {row.get('НомерСтроки')}: працівника не перенесено")
		for day in range(1, 32):
			work_date = add_days(period, day - 1)
			if str(work_date)[:7] != period[:7]:
				break
			mark = _mark(ctx, row.get(f"ПервыйВидВремени{day}"))
			if not mark:
				continue
			hours = num(row.get(f"ПервыйЧасов{day}"))
			extra = sum(num(row.get(f"{n}Часов{day}")) for n in ("Второй", "Третий", "Четвертый")
				if _mark(ctx, row.get(f"{n}ВидВремени{day}")) == "worked")
			days.append({"employee": employee, "work_date": str(work_date), "mark": mark, "hours": hours,
				"overtime_hours": extra or None})
	if not days:
		return []
	return [("Timesheet", {
		"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19], "organization": org,
		"department": ctx.ref(r.get("ПодразделениеОрганизации"), "Business Unit") or _employees_department(days)
			or docs.default_department(ctx),
		"period_month": period, "comment": text(r.get("Комментарий")) or f"З 1С: Табель № {text(r.get('Номер'))}",
		"days": days})]


@_documents().mapper("Документ.ИзменениеПараметровРасчетаИндексацииПоДолжностям")
def indexation_base_change(ctx, r):
	"""Зміна параметрів розрахунку індексації по посадах 1С → «Зміна базового місяця індексації»."""
	rows = []
	for row in r.get("ШтатныеЕдиницы") or []:
		position = ctx.ref(row.get("Должность"), "Position")
		if not position:
			raise ValueError(f"рядок {row.get('НомерСтроки')}: посаду не перенесено")
		rows.append({"change_date": date(row.get("ДатаИзменения")) or date(r["Дата"]), "position": position,
			"department": ctx.ref(row.get("ПодразделениеОрганизации"), "Business Unit")})
	if not rows:
		return []
	return [("Indexation Base Change", {"posting_date": date(r["Дата"]), "posting_time": r["Дата"][11:19],
		"organization": ctx.ref(r.get("Организация"), "Organization"),
		"comment": text(r.get("Комментарий")) or f"З 1С: Изменение параметров расчета индексации № {text(r.get('Номер'))}",
		"positions": rows})]


def consumer_price_indices(path="/home/frappe/utp-dump", dry=True):
	"""Індекси інфляції 1С (РегистрСведений.ИндексИнфляции) → «Індекси споживчих цін» (наявні місяці не змінюються)."""
	from beeone_app.migration.utp.base import Context

	ctx = Context(path)
	made = 0
	for r in ctx.pkg.records("РегистрСведений.ИндексИнфляции"):
		month = (r.get("Период") or "")[:7]
		if not month or frappe.db.exists("Consumer Price Index", month) or not r.get("Индекс"):
			continue
		frappe.get_doc({"doctype": "Consumer Price Index", "month": month + "-01", "index_value": r["Индекс"],
			"comment": "З 1С (ИндексИнфляции)"}).insert(ignore_permissions=True)
		made += 1
	if dry:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	print({"indices": made, "dry": bool(dry)})
	return made
